"""Compare kept renders of benchmark runs with the same inputs: file sha, then a streamed frame-by-frame pixel diff.

Memory is bounded: both videos are decoded through pipes one RGB frame at a time (~2 frames resident), never whole.
(An earlier version decoded entire 1080p renders into RAM, ~7 GB each, and hung a 15 GB laptop.)

usage: python docs/campaign-a/evidence/A7-det-compare.py WORK_A WORK_B [...]   (each WORK is reports/a7/work/<label>/r1)
"""
import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def size(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True, check=True).stdout.strip().split(",")
    return int(out[0]), int(out[1])


def stream(p):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(p), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, bufsize=0)


def read_exact(fh, n):
    buf = bytearray()
    while len(buf) < n:
        b = fh.read(n - len(buf))
        if not b:
            return None
        buf += b
    return bytes(buf)


def diff(pa, pb):
    w, h = size(pa)
    assert size(pb) == (w, h)
    n = w * h * 3
    a, b = stream(pa), stream(pb)
    frames = differing = worst = 0
    worst_px = 0
    mean_sum = 0.0
    try:
        while True:
            fa, fb = read_exact(a.stdout, n), read_exact(b.stdout, n)
            if fa is None or fb is None:
                tail = "equal length" if fa is None and fb is None else "LENGTH DIFFERS"
                break
            if fa != fb:
                d = np.abs(np.frombuffer(fa, np.uint8).astype(np.int16) - np.frombuffer(fb, np.uint8).astype(np.int16)).reshape(h, w, 3)
                differing += 1
                worst = max(worst, int(d.max()))
                worst_px = max(worst_px, int((d.max(axis=2) > 8).sum()))
                mean_sum += float(d.mean())
            frames += 1
    finally:
        for p in (a, b):
            p.kill()
            p.wait()
    mean = mean_sum / differing if differing else 0.0
    return f"frames {frames} ({tail}), differing {differing}, max |d| {worst}, mean |d| on differing {mean:.4f}, max pixels>8 in a frame {worst_px}"


def tree_sha(d):
    h = hashlib.sha256()
    for f in sorted(Path(d).rglob("*")):
        if f.is_file():
            h.update(str(f.relative_to(d)).replace("\\", "/").encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:12]


works = [Path(w) for w in sys.argv[1:]]
name = lambda w: w.parent.name
print("compositions:", {name(w): tree_sha(w / "build" / "compositions") for w in works}, flush=True)
print("films:", {name(w): [sha(f) for f in sorted((w / "cache" / "films").glob("*.mp4"))] for w in works}, flush=True)
for k in sorted(f.name for f in (works[0] / "cache" / "renders").glob("*.mp4")):
    paths = [w / "cache" / "renders" / k for w in works]
    print(f"render {k[:10]} sha", " ".join(sha(p) if p.exists() else "missing" for p in paths), flush=True)
    # pairs: each run vs its own repeat, and GPU vs software (argv order: gpu-a gpu-b sw-a sw-b)
    for i, j in ((0, 1), (2, 3), (0, 2)):
        if j < len(paths) and paths[i].exists() and paths[j].exists() and sha(paths[i]) != sha(paths[j]):
            print(f"   {name(works[i])} vs {name(works[j])}: {diff(paths[i], paths[j])}", flush=True)
        elif j < len(paths):
            print(f"   {name(works[i])} vs {name(works[j])}: identical file", flush=True)
