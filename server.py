"""Loopback UI and JSON endpoints. Browser inference is validated on the server."""
import json
import secrets
import shutil
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs,urlsplit
from urllib.request import urlopen

import brief
from assessment import assess
from feeds import collect
from trip import ROOT, airport, bounds, resolve

FILES = {'/':'index.html','/app.js':'app.js','/app.css':'app.css','/plane.svg':'plane.svg','/sky.svg':'sky.svg',
         '/inference.js':'inference.js','/vendor/wllama.js':'vendor/wllama.js',
         '/vendor/wllama.wasm':'vendor/wllama.wasm'}
MIME = {'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8',
        'css':'text/css; charset=utf-8','svg':'image/svg+xml','wasm':'application/wasm'}


class Desk(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self,model=None):
        super().__init__(('127.0.0.1',0),Handler)
        self.origin = 'http://127.0.0.1:'+str(self.server_port)
        self.model = model
        self.pending = {}
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(3)

    def remember(self,result):
        token = secrets.token_urlsafe(18)
        with self.lock:
            now = time.monotonic()
            self.pending = {k:v for k,v in self.pending.items() if now-v[0]<240}
            if len(self.pending)>=16:
                self.pending.pop(next(iter(self.pending)))
            self.pending[token] = (now,result)
        return token


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(35)

    def log_message(self,*args):
        pass

    def headers_for(self,code,size,mime):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(size))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Opener-Policy','same-origin')
        self.send_header('Cross-Origin-Embedder-Policy','require-corp')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'wasm-unsafe-eval' blob:; "
                         "worker-src 'self' blob:; connect-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()

    def reply(self,data,code=200):
        body = json.dumps(data,default=lambda t:t.isoformat(),allow_nan=False).encode()
        self.headers_for(code,len(body),'application/json; charset=utf-8')
        self.wfile.write(body)

    def allowed(self):
        return (self.headers.get('Host')==self.server.origin[7:]
                and self.headers.get('Origin',self.server.origin)==self.server.origin)

    def do_GET(self):
        if not self.allowed():
            return self.reply({'error':'Local requests only.'},403)
        path = urlsplit(self.path)
        if path.path=='/api/health':
            ready = False
            if self.server.model:
                try:
                    with urlopen(self.server.model+'/health',timeout=1) as resp:
                        ready = resp.status==200
                except OSError:
                    pass
            return self.reply(dict(app='Flight Desk',ready=True,model='native' if ready else 'browser',
                                   nativeReady=ready,browserWeights=(ROOT/'.runtime/model.gguf').is_file()))
        if path.path=='/api/airports':
            try:
                code = parse_qs(path.query).get('code',[''])[0]
                return self.reply(bounds(airport(code),datetime.now(UTC)))
            except ValueError as exc:
                return self.reply({'error':str(exc)},400)
        if path.path=='/model.gguf':
            file,mime = ROOT/'.runtime/model.gguf','application/octet-stream'
        elif path.path in FILES:
            file = ROOT/'web'/FILES[path.path]
            mime = MIME[file.suffix[1:]]
        else:
            return self.reply({'error':'Unknown resource.'},404)
        if not file.is_file():
            return self.reply({'error':'Resource missing.'},404)
        try:
            with file.open('rb') as stream:
                self.headers_for(200,file.stat().st_size,mime)
                shutil.copyfileobj(stream,self.wfile,1024*1024)
        except OSError:
            pass

    def do_POST(self):
        req_id,start = secrets.token_hex(4),time.monotonic()
        try:
            if not self.allowed():
                return self.reply({'error':'Local requests only.'},403)
            if self.path not in ('/api/assess','/api/brief'):
                return self.reply({'error':'Unknown endpoint.'},404)
            if self.headers.get_content_type()!='application/json':
                return self.reply({'error':'Expected JSON.'},415)
            length = int(self.headers.get('Content-Length','0'))
            if not 0<length<=4096 or self.headers.get('Transfer-Encoding'):
                return self.reply({'error':'Invalid request size.'},413)
            data = json.loads(self.rfile.read(length))
            if self.path=='/api/brief':
                return self.confirm(data)
            if not self.server.slots.acquire(False):
                return self.reply({'error':'Busy. Try again shortly.'},503)
            try:
                trip = resolve(data,datetime.now(UTC))
                feeds = collect(trip)
                now = datetime.now(UTC)
                result = assess(resolve(data,now),feeds,now)
                print(req_id,'feeds',round(time.monotonic()-start,2),
                      ','.join(c['state'] for c in result['coverage']))
                if self.server.model:
                    result['briefing'] = brief.native(result,self.server.model)
                else:
                    result['briefing'] = brief.fallback(result)
                if self.server.model:
                    return self.reply(result)
                return self.reply(dict(result,inference=dict(brief.task(result),token=self.server.remember(result))))
            finally:
                self.server.slots.release()
        except (ConnectionError,TimeoutError):
            pass
        except (ValueError,RecursionError) as exc:
            self.reply({'error':str(exc) if type(exc)==ValueError else 'Invalid JSON.'},400)
        except Exception as exc:
            print(req_id,'error',type(exc).__name__)
            self.reply({'error':'Assessment failed. Please retry.'},500)
        finally:
            print(req_id,'complete',round(time.monotonic()-start,2))

    def confirm(self,data):
        if not isinstance(data,dict) or not isinstance(data.get('token'),str):
            raise ValueError('Invalid token.')
        with self.server.lock:
            pending = self.server.pending.pop(data['token'],None)
        if not pending or time.monotonic()-pending[0]>=240:
            raise ValueError('Assessment expired. Assess again.')
        result = pending[1]
        try:
            return self.reply({'briefing':brief.validate(data.get('proposal'),result)})
        except ValueError:
            if data.get('retry') is False:
                return self.reply({'inference':dict(brief.task(result,True),token=self.server.remember(result))})
            return self.reply({'briefing':result['briefing']})
