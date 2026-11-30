"""A4 / AC-16 reproducer: a renderer that silently returns a SHORTER but valid scene is accepted.

Simulates the failure at the render-stage boundary: the cached render object for the hello scene is replaced
(through the real CacheStore.publish, so A2 integrity checks are satisfied) by an 8.0 s cut of the real 9.0 s
render. The next production reuses it; on baseline the verifier derives the expected duration from the rendered
parts, so the truncated film is VERIFIED and published.

usage: python A4-repro-ac16.py <scratch-root>     (needs the full local installation; writes only under <scratch-root>)
"""
import subprocess
import sys
from pathlib import Path

from aethercartoon import screenplay
from aethercartoon.cache import CacheStore, validate_media
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer

root = Path(sys.argv[1])
s = Settings(cache_dir=root / "cache", build_dir=root / "build", output_dir=root / "out")
sp = Path(__file__).resolve().parents[3] / "examples" / "films" / "hello.screenplay.json"
first = Producer(s).produce(screenplay.load(sp, s), root / "out" / "hello")
rkey = first["scenes"][0]["render_key"]
store = CacheStore(s.cache_dir, "renders", ".mp4")
cut = root / "truncated.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(store.path(rkey)), "-t", "8", "-c", "copy", str(cut)], check=True)
store.publish(rkey, cut, validate_media(cut, need_audio=True, fps=24), {"compile": first["scenes"][0]["compile_key"]})
# A downstream key change (fps is identical, but bypass normalize/film caches) so the truncated render is consumed:
for d in ("parts", "films"):
    for f in (s.cache_dir / d).glob("*"):
        f.unlink()
second = Producer(s).produce(screenplay.load(sp, s), root / "out" / "hello")
print("authored scene duration (compiler timings):", second["scenes"][0]["timings"]["duration"])
print("film duration:", round(second["output"]["duration"], 3), "expected_duration:", second["output"]["expected_duration"])
print("published state:", second["published"]["state"])
print("AC-16 REPRODUCED" if second["published"]["state"] == "verified" and second["output"]["duration"] < 8.9 else "not reproduced")
