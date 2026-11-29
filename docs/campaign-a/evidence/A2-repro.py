"""A2 reproducers against the A1 head (run from repo root with the venv). Each prints REPRODUCED or not."""
import copy, json, os, shutil, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, '.')
from aethercartoon import screenplay, util, tts
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer

s = Settings()
hello = json.loads(Path('examples/films/hello.screenplay.json').read_text(encoding='utf-8'))
tmp = Path(tempfile.mkdtemp())

# AC-02: compile key ignores bytes of referenced assets (and relative paths are not even resolvable).
img = tmp / 'bg.png'; img.write_bytes(b'A' * 100)
d = copy.deepcopy(hello); d['scenes'][0]['background']['image'] = 'bg.png'
sp = tmp / 'x.screenplay.json'; sp.write_text(json.dumps(d), encoding='utf-8')
plan1 = screenplay.load(sp, s)
k1 = util.stable_hash({"scene": plan1.scenes[0].upstream})
st = img.stat(); img.write_bytes(b'B' * 100); os.utime(img, (st.st_atime, st.st_mtime))
k2 = util.stable_hash({"scene": screenplay.load(sp, s).scenes[0].upstream})
print('AC-02', 'REPRODUCED: same compile-key input after asset bytes changed' if k1 == k2 else 'not reproduced')

# AC-05: sha256_file memo trusts (path, mtime, size): same-size same-mtime rewrite returns the stale digest.
f = tmp / 'f.bin'; f.write_bytes(b'1' * 64); h1 = util.sha256_file(f); st = f.stat()
f.write_bytes(b'2' * 64); os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
print('AC-05a', 'REPRODUCED: stale digest after same-size/mtime rewrite' if util.sha256_file(f) == h1 else 'not reproduced')

# AC-05: a truncated-but-readable render is trusted by media_ok (header-only check).
src = tmp / 'v.mp4'
os.system(f'ffmpeg -v error -y -f lavfi -i testsrc=size=320x240:rate=24 -t 4 -pix_fmt yuv420p -movflags +faststart "{src}"')
data = src.read_bytes(); bad = tmp / 'bad.mp4'; bad.write_bytes(data[: len(data) // 2])
print('AC-05b', 'REPRODUCED: media_ok(True) for truncated MP4' if util.media_ok(bad) else 'not reproduced (ffprobe rejects)')

# AC-06: --force does not bypass the speech cache.
eng = tts.SpeechEngine(s); p = Producer(s, force=True)
print('AC-06', 'REPRODUCED: Producer(force=True) speech engine has no force flag' if not getattr(p.speech, 'force', False) else 'not reproduced')

# AC-04: compile key uses git HEAD only; a dirty tracked file in the fork would not change it.
print('AC-04', 'REPRODUCED (static): compile key = {scene, char_commit, engine}; no content fingerprint' if 'char_commit' in Path('aethercartoon/pipeline.py').read_text(encoding='utf-8') else '?')

# AC-11: speed rounding collision in speech key.
print('AC-11', 'REPRODUCED: speed 1.0 and 1.0004 share a key' if eng.key('Hi', 'af_heart', 1.0, 'en-us') == eng.key('Hi', 'af_heart', 1.0004, 'en-us') else 'not reproduced')
shutil.rmtree(tmp, ignore_errors=True)
