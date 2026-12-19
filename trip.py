"""Trip input and airport-local time conversions. All internal instants are UTC."""
import csv
import re
import zipfile
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
INDEX = {}
with (ROOT/'data/airports.csv').open(encoding='utf-8', newline='') as f:
    for row in csv.DictReader(f):
        row['code'] = row['iata'] or row['icao']
        for code in {row['iata'], row['icao']}:
            if code and code.isalpha():
                INDEX[code] = row if code not in INDEX else None


@lru_cache
def zone(name):
    with zipfile.ZipFile(ROOT/'data/zones.zip') as z, z.open(name) as stream:
        return ZoneInfo.from_file(stream, key=name)


def airport(code):
    key = code.strip().upper() if isinstance(code, str) else ''
    if key in {'NYC','WAS','CHI','YTO','YMQ','LON','QDF','DTT','JZU'}:
        raise ValueError('Use one airport, not a metropolitan code. Try JFK or LGA for New York.')
    if not re.fullmatch('[A-Z]{3,4}', key) or not INDEX.get(key):
        raise ValueError('Enter a specific U.S. IATA or ICAO airport, such as JFK or KSFO.')
    return INDEX[key]


def bounds(a, now):
    today = now.astimezone(zone(a['tz'])).date()
    return dict(a, today=str(today), tomorrow=str(today+DAY), last=str(today+6*DAY))


def local(instant, a):
    return instant.astimezone(zone(a['tz'])).strftime('%b %d %Y, %H:%M %Z')


def utc_at(day, clock, tz):
    if not re.fullmatch(r'[0-2]\d:[0-5]\d', clock) or int(clock[:2]) > 23:
        raise ValueError('Enter local time in HH:MM format.')
    wall = datetime.combine(day, time.fromisoformat(clock))
    choices = {wall.replace(tzinfo=tz, fold=fold).astimezone(UTC) for fold in (0, 1)}
    valid = [t for t in choices if t.astimezone(tz).replace(tzinfo=None) == wall]
    if len(valid) != 1:
        raise ValueError(f'{clock} is skipped or repeated by the clock change in {tz.key}. Choose another time.')
    return valid[0]


def endpoint(a, day, clock, role, now):
    tz = zone(a['tz'])
    target = utc_at(day, clock, tz) if clock else None
    start, end = ((target-HOUR, target+HOUR) if target else
                  (utc_at(day,'00:00',tz), utc_at(day+DAY,'00:00',tz)))
    passed = (target or end) <= now
    effective = end if passed else max(now,start)
    label = 'Time passed' if passed else ('Timed window' if clock else 'Day-level assessment')
    return dict(a, role=role, day=str(day), clock=clock, target=target, start=start,
                effective=effective, end=end, passed=passed, label=label,
                window=local(start,a)+' – '+local(end,a),
                remaining=local(effective,a) if start < effective < end else None)


def resolve(fields, now):
    keys = {'origin','destination','date','departure','arrival','nextDay'}
    if (not isinstance(fields,dict) or set(fields)-keys
            or any(not isinstance(v, bool if k=='nextDay' else str) for k,v in fields.items())):
        raise ValueError('Invalid trip fields.')
    src, dst = airport(fields.get('origin')), airport(fields.get('destination'))
    if src == dst:
        raise ValueError('Choose two different airports.')
    raw = fields.get('date','')
    try:
        if not re.fullmatch(r'\d{4}-\d\d-\d\d',raw):
            raise ValueError
        day = date.fromisoformat(raw)
    except ValueError:
        raise ValueError('Choose a valid departure date.') from None
    limit = bounds(src, now)
    if not limit['today'] <= raw <= limit['last']:
        raise ValueError(f"Choose {limit['today']} through {limit['last']} in {src['tz']}.")
    arrive_day = day + DAY if fields.get('nextDay') else day
    dep = endpoint(src, day, fields.get('departure',''), 'Departure', now)
    arr = endpoint(dst, arrive_day, fields.get('arrival',''), 'Arrival', now)
    if dep['target'] and arr['target'] and arr['target'] <= dep['target']:
        raise ValueError('Arrival must be after departure in real time. Check local times or select Next day.')
    return [dep,arr]
