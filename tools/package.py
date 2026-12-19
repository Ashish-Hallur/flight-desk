"""Release only named files, never runtime state or private working data."""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = """
Start.cmd start.ps1 downloads.json launch.py server.py trip.py feeds.py assessment.py brief.py
web/index.html web/app.css web/app.js web/inference.js web/plane.svg web/sky.svg
web/vendor/wllama.js web/vendor/wllama.wasm web/vendor/LICENSE.txt
data/airports.csv data/zones.zip data/airports-license.txt data/llama-license.txt
data/tz-LICENSE.txt data/tz-LICENSE_APACHE.txt
docs/FlightDesk.png docs/Results.png docs/Example.png
tests/fixtures/nws.json tests/fixtures/taf.json tests/fixtures/faa.xml
tests/fixtures/taf-sfo-jfk.json tests/fixtures/faa-airspace.xml
tools/ui.cjs tools/vendor.py tools/package.py
README.md docs/TECHNICAL.md docs/TESTING.md docs/NOTICES.md tests/run.py tests/test_desk.py
""".split()
if __name__=='__main__':
    draft = '--draft' in sys.argv
    file = ROOT/('.work/draft.zip' if draft else 'Aleph-Assessment-Ashish-Hallur.zip')
    with zipfile.ZipFile(file.with_suffix('.part'),'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for rel in FILES:
            path = ROOT/rel
            if draft and not path.exists():
                continue
            assert path.resolve().is_relative_to(ROOT)
            content = path.read_bytes()
            if rel.endswith(('.cmd','.ps1')):
                content=content.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            z.writestr(rel,content)
    with zipfile.ZipFile(file.with_suffix('.part')) as z:
        assert not z.testzip()
        assert draft or sorted(z.namelist())==sorted(FILES)
        print(len(z.namelist()),'entries verified')
    file.with_suffix('.part').replace(file)
    print(file.name,file.stat().st_size)
