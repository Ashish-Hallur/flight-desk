"""Small, bounded live adapters. No test fixture is reachable from these paths."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit

NWS = 'https://api.weather.gov/points/'
AWC = 'https://aviationweather.gov/api/data/taf?ids='
FAA = 'https://nasstatus.faa.gov/api/airport-status-information'
HOSTS = {'api.weather.gov','aviationweather.gov','nasstatus.faa.gov'}
TTL = {'NWS':600,'AWC':300,'FAA':120}
CACHE = {}
LOCK = threading.Lock()
POOL = ThreadPoolExecutor(8)
State = Literal['ok','partial','unavailable','failure','stale']


@dataclass(frozen=True)
class Feed:
    source: str
    url: str
    fetched: datetime
    rows: list
    updated: datetime | None = None
    state: State = 'ok'
    note: str = ''
    cached: bool = False


def instant(value):
    if type(value) in (int,float):
        return datetime.fromtimestamp(value,UTC)
    dt = datetime.fromisoformat(value)
    if not dt.tzinfo:
        raise ValueError('Missing offset')
    return dt.astimezone(UTC)


def check(url):
    p = urlsplit(url)
    if p.netloc not in HOSTS or p.scheme != 'https':
        raise ValueError('Unexpected source')
    return url


class FixedHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(check(newurl)).netloc != urlsplit(req.full_url).netloc:
            raise ValueError('Unexpected redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def read(url, deadline, opener=None):
    req = urllib.request.Request(check(url),headers={
        'User-Agent':'FlightDesk/1.0 (Aleph local US travel assessment; Ashish Hallur)'})
    client = opener or urllib.request.build_opener(FixedHost())
    for attempt in range(2):
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        try:
            with client.open(req, timeout=min(5,remaining)) as resp:
                if resp.status == 204:
                    return b''
                body = resp.read(3000001)
                if len(body)>3000000:
                    raise ValueError('Oversize feed')
                return body
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt:
                raise
        except (TimeoutError,urllib.error.URLError,ConnectionError):
            if attempt:
                raise
        time.sleep(.25)


def text(value):
    return value.strip()[:600] if isinstance(value,str) else ''


def number(v):
    if isinstance(v,bool) or v is None:
        return None
    try:
        n = float(str(v).rstrip('+'))
        return n if 0 <= n < 100000 else None
    except ValueError:
        return None


def nws(data):
    props = data['properties']
    rows, bad = [], False
    for item in props['periods']:
        try:
            lo, hi = instant(item['startTime']),instant(item['endTime'])
            desc = text(item['shortForecast'])
            if hi <= lo or not desc:
                raise ValueError
            wind = text(item.get('windSpeed'))
            chance = number((item.get('probabilityOfPrecipitation') or {}).get('value'))
            if chance is not None and chance>100:
                chance = None
                bad = True
            facts = [desc]
            if wind:
                facts.append('Wind '+wind+' '+text(item.get('windDirection')))
            if chance is not None:
                facts.append(f'{chance:g}% precipitation')
            hazards = []
            for label,pattern in [('Thunderstorms',r'thunder|t-storm'),('Freezing weather',r'freezing|ice pellets|sleet'),
                                  ('Heavy snow',r'heavy snow|blizzard'),('Low visibility',r'dense fog'),
                                  ('Strong wind',r'high wind|hurricane|tropical storm|damaging wind')]:
                if re.search(pattern,desc,re.I):
                    hazards.append(label)
            gust = re.search(r'gusts?(?: up to| as high as| to)? (\d+) mph',desc,re.I)
            if gust and int(gust[1])>=35 and 'Strong wind' not in hazards:
                hazards.append('Strong wind')
            rows.append(dict(lo=lo,hi=hi,facts=' · '.join(facts),hazards=hazards,conditional=False))
        except (TypeError,ValueError,KeyError,AttributeError,OverflowError,OSError):
            bad = True
    return rows,instant(props['updateTime']) if props.get('updateTime') else None,bad


def taf_segment(x,lo,hi):
    start,end = max(lo,instant(x['timeFrom'])),min(hi,instant(x['timeTo']))
    if start>=end:
        raise ValueError
    change = text(x.get('fcstChange')).upper()
    prob = number(x.get('probability'))
    conditional = change.startswith(('TEMPO','PROB','INTER')) or prob is not None
    vis,gust = number(x.get('visib')),number(x.get('wgst'))
    layers = x.get('clouds') or []
    bases = [number(c.get('base')) for c in layers if c.get('cover') in ('BKN','OVC','VV')]
    ceiling = min((n for n in bases+[number(x.get('vertVis'))] if n is not None),default=None)
    wx = text(x.get('wxString')).upper()
    hazards, facts = [], []
    if change:
        facts.append(change)
    if prob is not None:
        facts.append(f'{prob:g}% probability')
    if vis is not None:
        facts.append(f"Visibility {x['visib']} mi")
        if vis<3:
            hazards.append('Low visibility')
    if ceiling is not None:
        facts.append(f'Ceiling {ceiling:g} ft')
        if ceiling<1000:
            hazards.append('Low ceiling')
    if gust is not None:
        facts.append(f'Gusts {gust:g} kt')
        if gust>=30:
            hazards.append('Strong wind')
    if 'TS' in wx or any(c.get('type')=='CB' for c in layers):
        hazards.append('Thunderstorms')
    if 'FZ' in wx:
        hazards.append('Freezing weather')
    if wx:
        facts.append(wx)
    if vis is None and ceiling is None and gust is None and not wx and not hazards:
        raise ValueError
    return dict(lo=start,hi=end,hazards=hazards,conditional=conditional,
                facts=' · '.join(facts) or 'Cumulonimbus')


def taf(data):
    if not isinstance(data,list):
        raise ValueError
    rows, bad = [], False
    for t in data:
        try:
            lo,hi = instant(t['validTimeFrom']),instant(t['validTimeTo'])
            rec = dict(code=t['icaoId'],updated=instant(t['issueTime']),lo=lo,hi=hi,
                       raw=text(t.get('rawTAF')),segments=[],incomplete=False)
            for x in t.get('fcsts') or []:
                try:
                    rec['segments'].append(taf_segment(x,lo,hi))
                except (TypeError,ValueError,KeyError,AttributeError,OverflowError,OSError):
                    rec['incomplete'] = True
            rows.append(rec)
        except (TypeError,ValueError,KeyError,AttributeError,OverflowError,OSError):
            bad = True
    return rows,None,bad


def stop_end(s, updated):
    # A clock without a date can support only a same-date, unambiguous short stop.
    offsets = {'UTC':0,'GMT':0,'EST':-5,'EDT':-4,'CST':-6,'CDT':-5,'MST':-7,'MDT':-6,'PST':-8,'PDT':-7}
    match = re.fullmatch(r'(\d{1,2}:\d\d [AP]M) ([A-Z]{3})',s.upper())
    if match and match[2] in offsets:
        tz = timezone(timedelta(hours=offsets[match[2]]))
        try:
            when = datetime.combine(updated.astimezone(tz).date(),datetime.strptime(match[1],'%I:%M %p').time(),tz)
            if updated < when <= updated+timedelta(hours=8):
                return when.astimezone(UTC)
        except ValueError:
            pass


def faa(body):
    if b'<!ENTITY' in body.upper():
        raise ValueError
    xml = ET.fromstring(body)
    if xml.tag!='AIRPORT_STATUS_INFORMATION':
        raise ValueError
    updated = datetime.strptime(xml.findtext('Update_Time','').strip(),'%a %b %d %H:%M:%S %Y GMT').replace(tzinfo=UTC)
    types = {'Ground_Stop_List':('Program','Ground stop'),'Ground_Delay_List':('Ground_Delay','Ground delay'),
             'Arrival_Departure_Delay_List':('Delay','General delay'),'Airport_Closure_List':('Airport','Closure notice')}
    # Airspace Flow Programs target a region or flow-control line, not an airport ID.
    en_route_lists = {'Airspace_Flow_List'}
    rows, bad = [], any(el.tag not in ('Update_Time','Dtd_File','Delay_type') for el in xml)
    for group in xml.findall('Delay_type'):
        if not any(el.tag in types or el.tag in en_route_lists for el in group):
            bad = True
        for container in group:
            if container.tag=='Name' or container.tag in en_route_lists:
                continue
            if container.tag not in types:
                bad = True
                continue
            tag,kind = types[container.tag]
            for el in container:
                code,reason = text(el.findtext('ARPT')),text(el.findtext('Reason'))
                if el.tag!=tag or not code:
                    bad = True
                    continue
                lo,hi,scope = updated,None,'known'
                direction = 'Arrival' if kind in ('Ground stop','Ground delay') else 'Both'
                facts = [reason or 'Reason not supplied']
                if kind=='Ground stop':
                    stop = text(el.findtext('End_Time'))
                    hi = stop_end(stop,updated)
                    if stop:
                        facts.append('Published end '+stop)
                elif kind=='Ground delay':
                    for label in ('Avg','Max'):
                        if el.findtext(label):
                            facts.append('Program '+label.lower()+' '+text(el.findtext(label)))
                elif kind=='Closure notice':
                    # Only unconditional AP CLSD plus an explicit UTC range can screen as a closure.
                    scope = 'uncertain'
                    if re.search(r'\b(?:NON SKED|TRANSIENT GA|VTOL|F-35|V-22|GENERAL AVIATION|MILITARY ONLY)\b',reason,re.I):
                        scope = 'limited'
                    interval = re.search(r'\b(\d{10})-(\d{10})\b',reason)
                    if interval:
                        try:
                            a,b = [datetime.strptime(t,'%y%m%d%H%M').replace(tzinfo=UTC) for t in interval.groups()]
                            if a<b:
                                lo,hi = a,b
                                if re.search(r'\bAP CLSD \d{10}-\d{10}$',reason) and scope!='limited':
                                    scope = 'known'
                        except ValueError:
                            bad = True
                    if hi is None:
                        facts.extend(text(el.findtext(k)) for k in ('Start','Reopen') if el.findtext(k))
                details = el.findall('Arrival_Departure') if kind=='General delay' else [None]
                if not details:
                    bad = True
                for detail in details:
                    info = facts[:]
                    if detail is not None:
                        direction = detail.get('Type','').title()
                        if direction not in ('Arrival','Departure','Both','Arrival/Departure'):
                            bad = True
                            continue
                        if direction=='Arrival/Departure':
                            direction='Both'
                        info.extend(k+' '+text(detail.findtext(k)) for k in ('Min','Max','Trend') if detail.findtext(k))
                    rows.append(dict(code=code,kind=kind,reason=reason,lo=lo,hi=hi,scope=scope,
                                     direction=direction,facts=' · '.join(info)))
    return rows,updated,bad


def fetch(source,url,reader=read):
    key = (source,url)
    with LOCK:
        old = CACHE.get(key)
    now = datetime.now(UTC)
    if old and (now-old.fetched).total_seconds()<TTL[source]:
        return replace(old,cached=True)
    target = url
    deadline = time.monotonic()+12
    try:
        body = reader(url,deadline)
        if source=='NWS' and body:
            hourly = json.loads(body)['properties'].get('forecastHourly')
            if not hourly:
                return Feed(source,url,now,[],state='unavailable',note='No hourly grid here.')
            if not check(hourly).startswith('https://api.weather.gov/gridpoints/'):
                raise ValueError
            target = hourly
            body = reader(target,deadline)
        if not body:
            note = 'AWC returned no current forecasts for the requested stations.' if source=='AWC' else 'No data returned.'
            return Feed(source,target,now,[],state='unavailable',note=note)
        rows,stamp,bad = faa(body) if source=='FAA' else (nws if source=='NWS' else taf)(json.loads(body))
        result = Feed(source,target,datetime.now(UTC),rows,stamp,'partial' if bad else 'ok',
                      'Some records could not be interpreted.' if bad else '')
        with LOCK:
            if len(CACHE)>=128:
                CACHE.pop(next(iter(CACHE)))
            CACHE[key] = result
        return result
    except Exception as exc:
        note = 'HTTP '+str(exc.code) if isinstance(exc,urllib.error.HTTPError) else (
            'Network timeout or connection failure' if isinstance(exc,OSError) else 'Unexpected feed format')
        if old:
            return replace(old,state='stale',cached=True,note=note+'. Cached context only.')
        return Feed(source,url,datetime.now(UTC),[],state='failure',note=note+'. Retry shortly.')


def collect(trip):
    requests = {a['code']:('NWS',NWS+f"{float(a['lat']):.4f},{float(a['lon']):.4f}") for a in trip}
    ids = ','.join(a['icao'] for a in trip if re.fullmatch('[A-Z]{4}',a['icao']))
    requests['taf'] = ('AWC',AWC+ids+'&format=json')
    requests['faa'] = ('FAA',FAA)
    jobs = {key:POOL.submit(fetch,*args) for key,args in requests.items() if key!='taf' or ids}
    done,_ = wait(jobs.values(),timeout=13)
    results = {}
    for key,(src,url) in requests.items():
        if key not in jobs:
            results[key] = Feed(src,'https://aviationweather.gov/data/api/',datetime.now(UTC),[],
                                state='unavailable',note='No terminal identifiers available.')
        elif jobs[key] in done:
            results[key] = jobs[key].result()
        else:
            results[key] = Feed(src,url,datetime.now(UTC),[],state='failure',note='Request budget exceeded.')
    return results
