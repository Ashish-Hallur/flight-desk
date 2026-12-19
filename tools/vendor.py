"""Rebuild the offline airport reference. Run from the project root."""
import csv, hashlib, io, json, zipfile, urllib.request
from pathlib import Path

REV = '2ebe87f9f98f76f6edb084ea51283b85f1b5fe0f'
BASE = 'https://raw.githubusercontent.com/mborsetti/airportsdata/' + REV + '/'
TZ = 'https://files.pythonhosted.org/packages/ce/e4/dccd7f47c4b64213ac01ef921a1337ee6e30e8c6466046018326977efd95/tzdata-2026.2-py2.py3-none-any.whl'

def download(url, sha=None):
    data = urllib.request.urlopen(url, timeout=45).read()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(url)
    return data

out = Path('data')
out.mkdir(exist_ok=True)
raw = download(BASE+'airportsdata/airports.csv','023864ede0b7242459020303cda77631c5f6132b39925cede1915d0cf05b97c4')
rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
print(rows[0])
zones = zipfile.ZipFile(io.BytesIO(download(TZ,'bbe9af844f658da81a5f95019480da3a89415801f6cc966806612cc7169bffe7')))
valid = []
with zipfile.ZipFile(out/'zones.zip','w',zipfile.ZIP_DEFLATED) as z:
    for row in rows:
        if row['country'] not in 'US AS PR VI GU MP UM'.split(): continue
        if not (row['iata'] or row['icao'].isalpha()): continue
        zone = row['tz']
        if 'tzdata/zoneinfo/'+zone not in zones.namelist(): continue
        if zone not in z.namelist(): z.writestr(zone,zones.read('tzdata/zoneinfo/'+zone))
        valid.append({k:row[k] for k in 'iata icao lid lat lon name tz'.split()})
with (out/'airports.csv').open('w',encoding='utf-8',newline='') as f:
    writer = csv.DictWriter(f,fieldnames=valid[0])
    writer.writeheader()
    writer.writerows(valid)
print(len(valid),[r for r in valid if r['iata'] in ['JFK','SFO','SJU','NYC','WAS','CHI','LAX','ANC']])
for name in zones.namelist():
    if 'LICENSE' in name:
        print(name)
        (out/('tz-'+Path(name).name+'.txt')).write_bytes(zones.read(name))
(out/'airports-license.txt').write_bytes(download(BASE+'LICENSE'))
