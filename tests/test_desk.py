import io
import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import assessment as risk
import brief
import feeds
import trip
from server import Desk

NOW = datetime(2026,12,17,19,45,tzinfo=UTC)
DIR = trip.ROOT/'tests/fixtures'
XML = (DIR/'faa.xml').read_bytes()
TAF = json.loads((DIR/'taf.json').read_bytes())
NWS = json.loads((DIR/'nws.json').read_bytes())
AIRSPACE_XML = (DIR/'faa-airspace.xml').read_bytes()
SFO_JFK_TAF = json.loads((DIR/'taf-sfo-jfk.json').read_bytes())
COVERAGE_NOW = datetime(2026,12,19,20,57,tzinfo=UTC)
H = trip.HOUR


def route(**options):
    return trip.resolve(dict({'origin':'JFK','destination':'SFO','date':'2026-12-17'},**options),NOW)


def sample(src,rows,stamp=NOW):
    return feeds.Feed(src,'https://example.invalid',NOW,rows,stamp)


def weather(low,high,hazards=None,conditional=False):
    return dict(lo=low,hi=high,conditional=conditional,hazards=hazards or [],facts='Example weather')


def sources(legs,include_faa=True):
    rows,stamp,_ = feeds.faa(XML)
    fs = {a['code']:sample('NWS',[weather(a['start'],a['end'])]) for a in legs}
    fs.update(taf=sample('AWC',[]),faa=sample('FAA',rows if include_faa else [],stamp))
    return fs


def scenario(**fields):
    legs = route(**fields)
    return risk.assess(legs,sources(legs),NOW)


class Input(unittest.TestCase):
    def test_codes(self):
        for short,long in [('jfk ',' KJFK'),('SFO','ksfo'),('HNL','PHNL'),('ANC','PANC'),
                           ('SJU','TJSJ'),('GUM','PGUM')]:
            self.assertEqual(trip.airport(short),trip.airport(long))
        for bad in ['NYC','LHR','EGLL','123','JFKX',None,'WAS','']:
            with self.assertRaises(ValueError):
                trip.airport(bad)

    def test_bounds(self):
        for opts in [dict(origin='ksfo'),dict(date=''),dict(date='2026-12-16'),dict(date='2026-12-24'),
                     dict(date='2026-02-30'),dict(arrival='25:00'),dict(nextDay=1),dict(foo=1)]:
            with self.assertRaises(ValueError):
                route(**opts)
        self.assertEqual(route(date='2026-12-23')[0]['day'],'2026-12-23')

    def test_clock(self):
        dep,arr=route(departure='17:00',arrival='14:01')
        self.assertEqual(dep['target'].hour,22)
        self.assertEqual(arr['target']-dep['target'],timedelta(minutes=1))
        for bad in ('14:00','13:59'):
            with self.assertRaises(ValueError):
                route(departure='17:00',arrival=bad)
        self.assertEqual(route(departure='22:00',arrival='01:00',nextDay=True)[1]['day'],'2026-12-18')
        self.assertIsNone(route(arrival='12:30')[0]['target'])
        self.assertIsNone(route(departure='16:00')[1]['target'])

    def test_elapsed(self):
        dep,arr=route(departure='14:30')
        self.assertTrue(dep['passed'])
        self.assertEqual(arr['effective'],NOW)
        self.assertEqual(route(departure='15:00')[0]['effective'],NOW)
        self.assertEqual(scenario(departure='10:00',arrival='11:00')['status'],risk.UNKNOWN)

    def test_dst(self):
        for day,bad,hours in [('2026-03-08','02:30',23),('2026-11-01','01:30',25)]:
            fields=dict(date=day,origin='JFK',destination='SFO')
            stamp=datetime.fromisoformat(day+'T05:00:00+00:00')
            dep=trip.resolve(fields,stamp)[0]
            self.assertEqual(dep['end']-dep['start'],hours*H)
            with self.assertRaisesRegex(ValueError,'skipped or repeated'):
                trip.resolve(dict(fields,departure=bad),stamp)

    def test_zones(self):
        for a in trip.INDEX.values():
            if a:
                self.assertEqual(trip.zone(a['tz']).key,a['tz'])


class Parsers(unittest.TestCase):
    def test_terminal(self):
        rec,_,bad=feeds.taf(TAF)
        self.assertFalse(bad)
        self.assertEqual(len(rec),2)
        self.assertNotIn('Low visibility',rec[0]['segments'][0]['hazards'])
        self.assertIn('Low ceiling',rec[1]['segments'][0]['hazards'])
        self.assertTrue(rec[0]['raw'].startswith('TAF KJFK'))

    def test_temporary(self):
        x=dict(TAF[0]['fcsts'][0],clouds=[{'cover':'SCT','base':100}],vertVis=750,
               probability=30,fcstChange='TEMPO',wxString='-TSRA FZRA',wgst=30,visib='2.5')
        r=feeds.taf([dict(TAF[0],fcsts=[x,{}])])[0][0]
        self.assertTrue(r['incomplete'])
        self.assertTrue(r['segments'][0]['conditional'])
        self.assertEqual(len(r['segments'][0]['hazards']),5)
        x.update(vertVis=1000,visib=3,wgst=29,wxString='')
        self.assertFalse(feeds.taf([dict(TAF[0],fcsts=[x])])[0][0]['segments'][0]['hazards'])
        self.assertFalse(feeds.taf([dict(TAF[0],fcsts=None)])[0][0]['segments'])

    def test_hourly(self):
        rows,stamp,bad=feeds.nws(NWS)
        self.assertFalse(bad)
        self.assertGreater(len(rows),100)
        self.assertIn('precipitation',rows[0]['facts'])
        base=NWS['properties']['periods'][0]
        rows,_,bad=feeds.nws({'properties':{'periods':[dict(base,shortForecast='Freezing rain and heavy snow'),{}]}})
        self.assertTrue(bad)
        self.assertEqual(len(rows[0]['hazards']),2)

    def test_faa(self):
        rows,_,bad=feeds.faa(XML)
        self.assertFalse(bad)
        self.assertIn('23 minutes',next(r for r in rows if r['kind']=='Ground delay')['facts'])
        self.assertEqual(rows[0]['hi'],NOW+timedelta(minutes=45))
        self.assertTrue(all(r['scope']=='limited' for r in rows if r['code'] in ['HNL','LAX']))
        self.assertTrue(feeds.faa(XML.replace(b'Ground_Stop_List',b'New_List'))[2])
        self.assertIsNone(feeds.stop_end('10:30 pm XYZ',NOW))

    def test_fetch_errors(self):
        feeds.CACHE.clear()
        for body,state in [(b'','unavailable'),(b'{','failure'),(b'{}','failure')]:
            self.assertEqual(feeds.fetch('AWC',feeds.AWC,lambda *_:body).state,state)
        def wrong(*args):
            return b'{"properties":{"forecastHourly":"https://example.org/gridpoints/abc"}}'
        self.assertEqual(feeds.fetch('NWS',feeds.NWS,wrong).state,'failure')
        with self.assertRaises(ValueError):
            feeds.check('https://api.weather.gov.fake.example/')
        for code,count in [(503,2),(404,1),(429,1)]:
            opener=MagicMock()
            opener.open.side_effect=urllib.error.HTTPError(feeds.FAA,code,'',{},None)
            with self.assertRaises(urllib.error.HTTPError):
                feeds.read(feeds.FAA,time.monotonic()+5,opener)
            self.assertEqual(opener.open.call_count,count)
        opener=MagicMock()
        opener.open.side_effect=TimeoutError
        with self.assertRaises(TimeoutError):
            feeds.read(feeds.FAA,time.monotonic()+5,opener)
        self.assertEqual(opener.open.call_count,2)

    def test_cache(self):
        feeds.CACHE.clear()
        first=feeds.fetch('FAA',feeds.FAA,lambda *_:XML)
        self.assertTrue(feeds.fetch('FAA',feeds.FAA,lambda *_:b'').cached)
        feeds.CACHE[('FAA',feeds.FAA)]=replace(first,fetched=first.fetched-H)
        cached=feeds.fetch('FAA',feeds.FAA,lambda *_:b'bad')
        self.assertEqual(cached.state,'stale')
        self.assertEqual(cached.rows,first.rows)
        feeds.CACHE.clear()


class Assessment(unittest.TestCase):
    def test_awc_published_window(self):
        rows,_,bad = feeds.taf(SFO_JFK_TAF)
        self.assertFalse(bad)
        fs = sources(route(origin='SFO',destination='JFK'))
        fs['taf'] = feeds.Feed('AWC',feeds.AWC,COVERAGE_NOW,rows)
        for fields,states in [
            (dict(date='2026-12-19',departure='14:00',arrival='22:30'), ['ok','ok']),
            (dict(date='2026-12-20'), ['partial','partial']),
            (dict(date='2026-12-21'), ['outside','outside']),
        ]:
            with self.subTest(fields=fields):
                legs = trip.resolve(dict(origin='SFO',destination='JFK',**fields),COVERAGE_NOW)
                cov = [c for c in risk.assess(legs,fs,COVERAGE_NOW)['coverage'] if c['source']=='AWC']
                self.assertEqual([c['state'] for c in cov],states)
                for c in cov:
                    self.assertTrue(c['span'])
                    if c['state']=='outside':
                        self.assertIn('Latest terminal forecast ends',c['note'])
                        self.assertTrue(c['gaps'])

        legs = trip.resolve(dict(origin='SFO',destination='JFK',date='2026-12-19'),COVERAGE_NOW)
        sfo = next(r for r in rows if r['code']=='KSFO')
        fs['taf'] = replace(fs['taf'],rows=[dict(sfo,segments=[])])
        cov = [c for c in risk.assess(legs,fs,COVERAGE_NOW)['coverage'] if c['source']=='AWC']
        self.assertEqual([c['state'] for c in cov],['unavailable','unavailable'])
        self.assertIn('without usable decoded periods',cov[0]['note'])
        self.assertIn('No terminal forecast returned for KJFK',cov[1]['note'])

    def test_faa_airspace_program_preserves_airport_coverage(self):
        rows,stamp,bad = feeds.faa(AIRSPACE_XML)
        self.assertFalse(bad)
        self.assertTrue(any(r['code']=='ASE' and r['kind']=='Ground delay' for r in rows))
        self.assertFalse(any(r['code']=='FCAMC1' for r in rows))
        legs = trip.resolve(dict(origin='SFO',destination='JFK',date='2026-12-19'),COVERAGE_NOW)
        fs = sources(legs)
        fs['faa'] = feeds.Feed('FAA',feeds.FAA,COVERAGE_NOW,rows,stamp)
        cov = [c for c in risk.assess(legs,fs,COVERAGE_NOW)['coverage'] if c['source']=='FAA']
        self.assertEqual([c['state'] for c in cov],['ok','ok'])
        self.assertTrue(all('No matching airport entry' in c['note'] for c in cov))
        self.assertTrue(all('listed update time' in c['note'] for c in cov))

        rows,stamp,bad = feeds.faa(AIRSPACE_XML.replace(b'<Ground_Delay>',b'<Unknown_Airport_Record>').replace(
            b'</Ground_Delay>',b'</Unknown_Airport_Record>'))
        self.assertTrue(bad)
        fs['faa'] = replace(fs['faa'],rows=rows,state='partial')
        cov = [c for c in risk.assess(legs,fs,COVERAGE_NOW)['coverage'] if c['source']=='FAA']
        self.assertEqual([c['state'] for c in cov],['partial','partial'])
        self.assertTrue(all('readable airport records' in c['note'] for c in cov))

    def test_boundaries(self):
        self.assertFalse(risk.overlap(NOW-H,NOW,NOW,NOW+H))
        self.assertEqual(risk.missing(NOW,NOW+3*H,[(NOW,NOW+H),(NOW+2*H,NOW+3*H)]),[(NOW+H,NOW+2*H)])
        self.assertEqual(risk.missing(NOW,NOW+H,[(NOW-H,NOW+2*H)]),[])

    def test_weather_group(self):
        legs=route()
        fs=sources(legs)
        w=weather(NOW,NOW+H,['Strong wind'])
        fs['JFK']=sample('NWS',[w])
        fs['taf']=sample('AWC',[dict(code='KJFK',lo=NOW,hi=NOW+H,raw='TAF',updated=NOW,
                                    segments=[w,dict(w,conditional=True)],incomplete=False)])
        r=risk.assess(legs,fs,NOW)
        self.assertEqual(r['status'],risk.POTENTIAL)
        self.assertEqual(len(r['findings']),2)
        self.assertEqual(len(r['findings'][0]['ids']),2)
        self.assertEqual(r['coverage'][1]['state'],'partial')

    def test_program_scope(self):
        r=scenario(origin='LAX',destination='MIA',arrival='15:00')
        self.assertEqual(r['status'],risk.REPORTED)
        self.assertEqual([f['condition'] for f in r['findings']],['Ground stop'])
        self.assertTrue(any(e['relevance']=='Other direction' for e in r['evidence']))
        self.assertIn('excluded',next(e for e in r['evidence'] if e['source']=='FAA')['relevance'])
        self.assertEqual(scenario(destination='MIA',arrival='16:30')['status'],risk.CLEAR)
        self.assertEqual(scenario(destination='MIA')['status'],risk.CLEAR)
        self.assertEqual(scenario(destination='SAN',arrival='12:00')['status'],risk.REPORTED)
        self.assertEqual(scenario(destination='SAN',arrival='15:00')['status'],risk.CLEAR)
        self.assertEqual(scenario(origin='MIA',departure='15:00')['status'],risk.REPORTED)
        self.assertEqual(scenario(destination='HNL',arrival='12:00')['status'],risk.CLEAR)
        self.assertEqual(scenario(destination='SNA',arrival='12:00')['status'],risk.POTENTIAL)

    def test_future(self):
        r=scenario(destination='MIA',date='2026-12-18',arrival='15:10')
        self.assertFalse(r['findings'])
        self.assertEqual(r['coverage'][-1]['state'],'ok')
        self.assertTrue(any(e['relevance']=='Outside window' for e in r['evidence'] if e['source']=='FAA'))
        legs=route(destination='LAX',date='2026-12-18')
        fs=sources(legs)
        closure=dict(fs['faa'].rows[-1],code='LAX',scope='known',lo=legs[1]['start'],hi=legs[1]['end'])
        fs['faa']=sample('FAA',[closure])
        self.assertEqual(risk.assess(legs,fs,NOW)['status'],risk.REPORTED)

    def test_no_data(self):
        legs=route(destination='MIA',arrival='15:00')
        fs=sources(legs)
        fs['faa']=replace(fs['faa'],updated=NOW-H)
        fs['MIA']=sample('NWS',[])
        r=risk.assess(legs,fs,NOW)
        self.assertEqual(r['status'],risk.UNKNOWN)
        self.assertEqual(r['coverage'][-1]['state'],'stale')
        fs['faa']=replace(fs['faa'],state='failure',note='Timeout')
        self.assertEqual(risk.assess(legs,fs,NOW)['coverage'][-1]['state'],'failure')
        self.assertEqual(scenario()['coverage'][-1]['state'],'ok')

    def test_ai(self):
        result=scenario(destination='MIA',arrival='15:00')
        plan=brief.fallback(result)
        proposal={k:plan[k] for k in ('ranked','action','why')}
        self.assertTrue(brief.validate(proposal,result)['ai'])
        for patch_ in [dict(action='normal'),dict(why='Delay of 90 minutes'),dict(why='Your flight is canceled.'),
                       dict(ranked=[['F1','E99']]),dict(ranked=[['F99','E1']]),dict(ranked=[])]:
            with self.assertRaises(ValueError):
                brief.validate(dict(proposal,**patch_),result)
        with patch('brief.urlopen',side_effect=TimeoutError):
            self.assertFalse(brief.native(result,'http://127.0.0.1')['ai'])
        def response(data):
            return io.BytesIO(json.dumps({'choices':[{'message':{'content':json.dumps(data)}}]}).encode())
        with patch('brief.urlopen',side_effect=[response({}),response(proposal)]) as mock:
            self.assertTrue(brief.native(result,'http://127.0.0.1')['ai'])
            self.assertEqual(mock.call_count,2)
        with patch('brief.urlopen',side_effect=[response({}),response({})]):
            self.assertFalse(brief.native(result,'http://127.0.0.1')['ai'])


class HTTP(unittest.TestCase):
    def test_surface(self):
        with Desk() as app:
            t=threading.Thread(target=app.serve_forever,daemon=True)
            t.start()
            try:
                for path in ('/','/api/health','/api/airports?code=JFK','/sky.svg'):
                    with urllib.request.urlopen(app.origin+path) as r:
                        self.assertEqual(r.status,200)
                for path,headers,data,code in [('/.runtime/port.txt',{},None,404),
                    ('/',{'Host':'invalid.example'},None,403),
                    ('/api/assess',{},b'{}',415),
                    ('/api/assess',{'Content-Type':'application/json'},b'x'*4100,413),
                    ('/api/assess',{'Content-Type':'application/json'},b'[]',400),
                    ('/api/assess',{'Content-Type':'application/json','Origin':'https://example.com'},b'{}',403)]:
                    with self.assertRaises(urllib.error.HTTPError) as exc:
                        urllib.request.urlopen(urllib.request.Request(app.origin+path,data,headers))
                    self.assertEqual(exc.exception.code,code)
            finally:
                app.shutdown()
                t.join()
