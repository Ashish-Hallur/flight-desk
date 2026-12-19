"""Risk rules. Only relevant records can produce a finding. Gaps are separate."""
from datetime import timedelta
import re

from trip import local, zone

REPORTED = 'Disruption reported'
POTENTIAL = 'Potential disruption'
CLEAR = 'No material signal in covered windows'
UNKNOWN = 'Insufficient coverage'
FRESH = {'FAA':20,'AWC':480,'NWS':720}  # maximum age of a product, minutes


def overlap(a,b,c,d):
    return max(a,c)<min(b,d)


def missing(low, high, spans):
    gaps = []
    cursor = low
    for start,end in sorted(spans):
        if start>cursor:
            gaps.append((cursor,min(high,start)))
        cursor = max(cursor,end)
        if cursor>=high:
            break
    if cursor<high:
        gaps.append((cursor,high))
    return gaps


def interval(lo,hi,a):
    return local(lo,a)+' – '+(local(hi,a) if hi else 'end unknown')


def assess(trip,feeds,now):
    coverage, evidence, signals = [], [], []
    for a in trip:
        code = a['code']
        for feed in (feeds[code],feeds['taf'],feeds['faa']):
            src = feed.source
            cov = dict(source=src,airport=code,role=a['role'],url=feed.url,fetched=feed.fetched,
                       updated=feed.updated,state=feed.state,note=feed.note,cached=feed.cached,
                       raw='',gaps=[],matched=0,span='')
            coverage.append(cov)
            if a['passed']:
                cov.update(state='elapsed',note='Selected time has passed. Excluded from this screen.')
                continue
            if feed.state in ('failure','unavailable'):
                continue
            rows = feed.rows
            if src=='AWC':
                rec = max((r for r in rows if r['code']==a['icao']),key=lambda r:r['updated'],default=None)
                if not rec:
                    description = 'No usable terminal forecast for ' if feed.state=='partial' else 'No terminal forecast returned for '
                    cov.update(state='unavailable',note=(description+a['icao']+'. '+feed.note).strip())
                    continue
                rows = rec['segments']
                cov.update(updated=rec['updated'],raw=rec['raw'],span=interval(rec['lo'],rec['hi'],a))
                if rec['incomplete']:
                    cov.update(state='partial',note='Some forecast groups were unreadable.')
            stamp = cov['updated']
            stale = feed.state=='stale' or (stamp is not None and (
                now-stamp>timedelta(minutes=FRESH[src]) or stamp>now+timedelta(minutes=10)))
            if stale:
                cov.update(state='stale',note=feed.note or 'Source timestamp outside freshness limits. Context only.')

            if src=='AWC' and not stale and not overlap(a['effective'],a['end'],rec['lo'],rec['hi']):
                if a['effective']>=rec['hi']:
                    note = 'Latest terminal forecast ends '+local(rec['hi'],a)+'. Recheck closer to travel.'
                else:
                    note = 'Latest terminal forecast starts '+local(rec['lo'],a)+', after this travel window.'
                cov.update(state='outside',note=note,gaps=[interval(a['effective'],a['end'],a)])
                continue

            def add(r,condition,relevance,level=None):
                eid = 'E'+str(len(evidence)+1)
                record = dict(id=eid,source=src,airport=code,role=a['role'],condition=condition,
                              kind='Reported' if src=='FAA' else 'Forecast',url=feed.url,
                              lo=r['lo'],hi=r['hi'],when=(('Reported ' if src=='FAA' and r['lo']==stamp else '')+
                                                       interval(r['lo'],r['hi'],a)),
                              updated=stamp,fetched=feed.fetched,facts=r['facts'],
                              conditional=r.get('conditional',False),direction=r.get('direction'),
                              relevance='Stale context' if stale else relevance)
                evidence.append(record)
                cov['matched']+=1
                if level and not stale:
                    signals.append((record,level))

            if src=='FAA':
                current = a['effective']<=now<a['end']
                today = str(now.astimezone(zone(a['tz'])).date())==a['day']
                for r in rows:
                    if not a['lid'] or r['code']!=a['lid']:
                        continue
                    hi = r['hi']
                    applies = (overlap(r['lo'],hi,a['effective'],a['end']) if hi else current)
                    level = None
                    if r['direction'] not in (a['role'],'Both'):
                        why = 'Other direction'
                    elif r['scope']=='limited':
                        why = 'Limited aircraft scope · excluded'
                    elif not applies:
                        why = 'Outside window' if hi else 'No published end time to match this window'
                    elif r['scope']=='uncertain':
                        why = 'Verify applicability'
                        if a['clock'] or hi:
                            level = 'possible'
                    elif not a['clock'] and today and r['kind']!='Closure notice':
                        why = 'Current context · no trip time'
                    else:
                        why,level = 'Relevant airport program','reported'
                    add(r,r['kind'],why,level)
                if not a['lid']:
                    cov.update(state='unavailable',note='No exact FAA location code.')
                elif not stale:
                    if cov['matched']:
                        detail = 'See direction, time and scope.'
                    elif feed.state=='partial':
                        detail = 'No matching entry in the readable airport records.'
                    else:
                        detail = 'No matching airport entry.'
                    cov['note'] = (feed.note+' '+detail+
                                   ' FAA reports airport conditions at the listed update time.').strip()
                continue

            spans = []
            if rows and not cov['span']:
                cov['span'] = interval(min(r['lo'] for r in rows),max(r['hi'] for r in rows),a)
            for r in rows:
                if not overlap(a['effective'],a['end'],r['lo'],r['hi']):
                    continue
                if not r['conditional']:
                    spans.append((r['lo'],r['hi']))
                why = 'Conditional' if r['conditional'] else 'In window'
                for hazard in r['hazards'] or ['Weather context']:
                    add(r,hazard,why,'possible' if r['hazards'] else None)
            gaps = missing(a['effective'],a['end'],spans)
            cov['gaps'] = [interval(lo,hi,a) for lo,hi in gaps]
            if gaps and not stale:
                cov['state'] = 'partial' if cov['matched'] else 'unavailable'
                if spans:
                    detail = 'Forecast covers only part of this window.'
                elif cov['matched']:
                    detail = 'Only conditional forecast groups overlap this window.'
                elif src=='AWC' and not rows:
                    detail = 'AWC supplied a terminal forecast without usable decoded periods.'
                else:
                    detail = 'No forecast periods overlap this window.'
                cov['note'] = (cov['note']+' '+detail).strip()

    findings = group(signals)
    weather_ok = all(any(c['airport']==a['code'] and c['source']!='FAA' and c['state']=='ok'
                         for c in coverage) for a in trip if not a['passed'])
    covered = weather_ok and any(not a['passed'] for a in trip)
    status = (REPORTED if any(f['level']=='reported' for f in findings) else POTENTIAL if findings
              else CLEAR if covered else UNKNOWN)
    gaps = [f"{c['airport']} {c['source']} · {c['note']}" for c in coverage
            if c['state'] not in ('ok','elapsed')]
    if all(a['passed'] for a in trip):
        gaps.append('Both endpoint times have passed. Select a future trip.')
    return dict(trip=trip,assessed=now,status=status,findings=findings,evidence=evidence,coverage=coverage,gaps=gaps)


def group(signals):
    """Merge overlapping or contiguous weather groups, preserving conditionality."""
    groups = []
    for e,level in sorted(signals,key=lambda pair:pair[0]['lo']):
        previous = next((g for g in reversed(groups) if g['airport']==e['airport']
                         and g['condition']==e['condition'] and g['conditional']==e['conditional']
                         and e['source']!='FAA' and g['hi']>=e['lo']),None)
        if previous:
            previous['hi'] = max(previous['hi'],e['hi'])
            previous['ids'].append(e['id'])
            continue
        groups.append(dict(id='F'+str(len(groups)+1),airport=e['airport'],role=e['role'],
                           condition=e['condition'],conditional=e['conditional'],level=level,
                           lo=e['lo'],hi=e['hi'],ids=[e['id']],related=[],operations=e['source']=='FAA'))
    for g in groups:
        if not g['operations']:
            continue
        report = next(e for e,l in signals if e['id']==g['ids'][0])
        for e,l in signals:
            if e['airport']!=g['airport'] or e['source']=='FAA' or e['hi']<=g['lo'] or (g['hi'] and e['lo']>=g['hi']):
                continue
            pattern = {'Thunderstorms':'thunder|convect','Strong wind':'wind','Freezing weather':'freez|ice',
                       'Low ceiling':'ceiling','Low visibility':'visib|fog','Heavy snow':'snow'}.get(e['condition'])
            if pattern and re.search(pattern,report['facts'],re.I):
                g['related'].append(e['id'])
    return sorted(groups,key=lambda g:(g['level']!='reported',g['conditional'],g['lo']))
