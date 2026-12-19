"""Own one app and at most one native model child per extracted folder."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))  # The embedded Python runtime uses an isolated ._pth.
import json
import os
import socket
import subprocess
import threading
import time
from urllib.request import urlopen
from server import Desk

CACHE = ROOT/'.runtime'
INFO = CACHE/'port.txt'


def open_app(base):
    print('Flight Desk:',base,flush=True)
    if not os.getenv('FLIGHT_DESK_TEST'):
        try:
            os.startfile(base)
        except OSError:
            print('Open the address above in Chrome or Edge.')


def up(base,path='/health'):
    try:
        with urlopen(base+path,timeout=1) as r:
            return r.status==200 and (path=='/health' or json.load(r).get('app')=='Flight Desk')
    except (OSError,ValueError):
        return False


def terminate(child):
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def model():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\CI\Policy') as key:
            if winreg.QueryValueEx(key,'VerifiedAndReputablePolicyState')[0]==1:
                print('Smart App Control is active. Using browser CPU inference for compatibility.')
                return None,None
    except OSError:
        pass
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
    base = 'http://127.0.0.1:'+str(port)
    child = None
    try:
        args = [CACHE/'llama/llama-server.exe','-m',CACHE/'model.gguf','--host','127.0.0.1',
                '--port',str(port),'-c','2048','-t',str(min(6,os.cpu_count() or 2)),
                '-ngl','0','--no-webui','--parallel','1']
        child = subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        if not supervise(child):
            terminate(child)
            print('Native process supervision not available. Using browser CPU inference.')
            return None,None
        for _ in range(100):
            if child.poll() is not None:
                print('Native model exit code:',hex(child.returncode & 0xffffffff))
                break
            if up(base):
                return child,base
            time.sleep(.25)
    except OSError as exc:
        print('Native runtime error:',exc.winerror)
    except BaseException:
        terminate(child)
        raise
    terminate(child)
    print('Windows policy, CPU compatibility or startup timeout prevented native inference.')
    print('Using the same Qwen weights in your browser on CPU. Keep Windows protections on.')
    return None,None


def supervise(child):
    """Windows closes this non-inheritable job handle even on console termination."""
    import ctypes as c
    from ctypes import wintypes as w
    api = c.WinDLL('kernel32',use_last_error=True)
    api.CreateJobObjectW.restype = w.HANDLE
    job = api.CreateJobObjectW(None,None)
    if not job:
        return False
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, x64. LimitFlags follows two LARGE_INTEGERs.
    data = (c.c_uint32*36)()
    data[4] = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    handle = w.HANDLE(job)
    if (api.SetInformationJobObject(handle,9,c.byref(data),c.sizeof(data))
            and api.AssignProcessToJobObject(handle,w.HANDLE(int(child._handle)))):
        return True  # the OS retains this handle until interpreter exit
    api.CloseHandle(handle)
    return False


def main():
    import msvcrt
    lock = (CACHE/'app.lock').open('a+b')
    try:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        until = time.monotonic()+40
        while time.monotonic()<until:
            try:
                port = int(INFO.read_text())
                base = 'http://127.0.0.1:'+str(port)
                if up(base,'/api/health'):
                    open_app(base)
                    return
            except (OSError,ValueError,OverflowError):
                pass
            time.sleep(.5)
        sys.exit('The existing window is still starting. Check its console.')
    child = None
    try:
        print('Starting local CPU model ...')
        child,base = model()
        with Desk(base) as app:
            INFO.write_text(str(app.server_port))
            worker = threading.Thread(target=app.serve_forever,daemon=True)
            worker.start()
            try:
                if not up(app.origin,'/api/health'):
                    sys.exit('Loopback access failed. Check your firewall or proxy settings.')
                open_app(app.origin)
                print('Keep this window open. Press Ctrl+C to quit.')
                while worker.is_alive():
                    time.sleep(.25)
            finally:
                app.shutdown()
    except KeyboardInterrupt:
        print('Stopping Flight Desk.')
    finally:
        terminate(child)
        INFO.unlink(missing_ok=True)
        lock.close()


if __name__=='__main__':
    main()
