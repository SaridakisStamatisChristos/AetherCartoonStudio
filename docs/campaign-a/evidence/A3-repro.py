"""A3 reproducers at the A2 head (real toolchain, isolated roots). Run from the repo root with the venv."""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, '.')
from aethercartoon import screenplay
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer

tmp = Path(tempfile.mkdtemp())
s = Settings(cache_dir=tmp / 'cache', build_dir=tmp / 'build', output_dir=tmp / 'out')
d = json.loads(Path('examples/films/hello.screenplay.json').read_text(encoding='utf-8'))
sp = tmp / 'h.screenplay.json'; out = tmp / 'out' / 'hello'
sp.write_text(json.dumps(d), encoding='utf-8')
m1 = Producer(s).produce(screenplay.load(sp, s), out)
print('AC-04/INV-04 film published before verification ran:', (out / 'film.mp4').exists() and not (out / 'verify.json').exists())
d['subtitles'] = False; d['poster'] = False
sp.write_text(json.dumps(d), encoding='utf-8')
m2 = Producer(s).produce(screenplay.load(sp, s), out)
print('AC-18 stale sidecars survive after disabling subtitles/poster:', (out / 'film.srt').exists(), (out / 'film.jpg').exists(), '| manifest srt =', m2['output']['srt'])
absolute = [k for k in ('path',) if Path(m2['output'][k]).is_absolute()] + [f"scenes[{i}].composition" for i, sc in enumerate(m2['scenes']) if Path(sc['composition']).is_absolute()]
print('AC-17 absolute local paths in manifest:', absolute)
print('AC-03 composition dir depends only on film/scene id:', m2['scenes'][0]['composition'].endswith(str(Path('build/hello/hello/composition'))))
