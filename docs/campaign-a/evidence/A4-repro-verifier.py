"""A4 reproducer: counterexamples the v0.1-A3 verifier accepts (run against one real, verified generation).

  AC-08  film audio replaced by an unrelated 440 Hz tone gated to the subtitle windows (silence elsewhere)
  AC-13  every SRT end time moved 2 s later
  AC-07  video replaced by one frozen frame (mouths never move) with a slow pan: lip-sync passes on cue files alone
  frozen actor + moving camera: same mutant, 'animation' passes on whole-frame differences

usage: python A4-repro-verifier.py <generation-dir> <scratch-dir>
Copies the generation per mutant; never modifies the input. Prints the verifier verdict for each mutant.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from aethercartoon.verify import verify_film

gen, scratch = Path(sys.argv[1]), Path(sys.argv[2])
mf = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
lines, dur = mf["output"]["lines"], mf["output"]["duration"]


def mutant(name):
    d = scratch / name
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(gen, d)
    return d


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


results = {}
# AC-08
d = mutant("ac08-tone")
gate = "+".join(f"between(t,{l['start']},{l['end']})" for l in lines)
ff("-i", gen / "film.mp4", "-f", "lavfi", "-t", dur, "-i", "sine=frequency=440:sample_rate=48000",
   "-filter_complex", f"[1:a]volume='0.1*({gate})':eval=frame,aformat=channel_layouts=stereo[a]", "-map", "0:v", "-map", "[a]",
   "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", d / "film.mp4")
results["AC-08 unrelated gated tone"] = verify_film(d, sheet=False, write=False)
# AC-13
d = mutant("ac13-srt-end")
srt = (d / "film.srt").read_text(encoding="utf-8")
def later(m):
    h, mi, s, ms = map(int, m.groups()); t = h * 3600000 + mi * 60000 + s * 1000 + ms + 2000
    return f"--> {t // 3600000:02d}:{t // 60000 % 60:02d}:{t // 1000 % 60:02d},{t % 1000:03d}"
(d / "film.srt").write_text(re.sub(r"--> (\d+):(\d+):(\d+),(\d+)", later, srt), encoding="utf-8")
results["AC-13 SRT end +2 s"] = verify_film(d, sheet=False, write=False)
# AC-07 + frozen actor with moving camera
d = mutant("ac07-frozen-pan")
w, h, fps = mf["film"]["width"], mf["film"]["height"], mf["film"]["fps"]
ff("-ss", "0.5", "-i", gen / "film.mp4", "-frames:v", "1", d / "still.png")
ff("-loop", "1", "-framerate", fps, "-t", dur, "-i", d / "still.png", "-i", gen / "film.mp4",
   "-filter_complex", f"[0:v]scale={int(w * 1.2)}:-2,crop={w}:{h}:x='t*{int(w * 0.2) / dur:.3f}':y=0,format=yuv420p[v]",
   "-map", "[v]", "-map", "1:a", "-r", fps, "-c:v", "libx264", "-crf", "18", "-c:a", "copy", d / "film.mp4")
(d / "still.png").unlink()
results["AC-07 frozen mouths + pan"] = verify_film(d, sheet=False, write=False)

for name, rep in results.items():
    failed = [k for k, c in rep["checks"].items() if not c["pass"]]
    print(f"{name:32s} verdict={'PASS' if rep['pass'] else 'FAIL'} failed={failed}")
