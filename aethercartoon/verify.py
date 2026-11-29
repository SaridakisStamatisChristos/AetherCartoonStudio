"""Automatic acceptance checks for a produced film (reads outputs/<film>/manifest.json).

Checks (each PASS/FAIL with numbers, written to verify.json):
  decode        ffmpeg decodes every frame without error
  format        resolution / fps as requested, an audio stream exists
  duration      film length = sum(scenes) - transitions (+/- 0.2 s)
  speech        every subtitle window carries audio above -45 dBFS; the last line ends inside the film
  silence       pauses between lines are quieter than the lines around them
  subtitles     the SRT has one entry per spoken line, in order, matching the manifest
  lipsync       every line has a mouth-cue file: open shapes during speech, closed at the end, length = WAV length
  animation     frames sampled inside each scene differ (the picture moves)
  continuity    each character keeps one rig and one voice in every scene; the rig is in each compiled composition;
                every line was synthesized with the character's library voice
Also writes continuity.png: a frame from each scene, side by side, for human review.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

from .config import AetherError
from .util import ffprobe, read_json, write_json

SPEECH_DBFS = -45.0
OPEN_SHAPES = set("BCDEFGH")
CLOSED_SHAPES = set("XA")


def _pcm(video: Path, sr: int = 16000):
    import numpy as np
    import soundfile as sf

    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", str(sr), str(wav)], check=True)
        data, rate = sf.read(wav)
    return np.asarray(data, dtype="float64"), rate


def _dbfs(x) -> float:
    import numpy as np

    if x.size == 0:
        return -120.0
    r = float(np.sqrt(np.mean(x ** 2)))
    return round(20 * math.log10(r), 1) if r > 1e-9 else -120.0


def _frame(video: Path, t: float, w: int = 160):
    import numpy as np

    proc = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={w}:-2,format=gray",
                           "-f", "rawvideo", "-"], capture_output=True)
    return np.frombuffer(proc.stdout, dtype="uint8").astype("float64")


def _cues(composition: Path, wav_name: str):
    stem = Path(wav_name).stem.replace("-", "_")
    f = composition / f"{stem}.cues.js"
    if not f.is_file():
        return None
    m = re.search(r"=\s*(\{.*\})\s*;?\s*$", f.read_text(encoding="utf-8"), re.S)
    return json.loads(m.group(1)) if m else None


def _srt(path: Path):
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8").strip())
    out = []
    for b in blocks:
        m = re.search(r"(\d+):(\d+):(\d+),(\d+)\s*-->\s*(\d+):(\d+):(\d+),(\d+)", b)
        if m:
            g = list(map(int, m.groups()))
            out.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, " ".join(b.splitlines()[2:]).strip()))
    return out


def verify_film(out_dir: Path, library: dict | None = None, sheet: bool = True, write: bool = True) -> dict:
    """write=False: read-only re-verification (a published generation is never modified)."""
    from .publish import resolve

    out_dir = resolve(Path(out_dir))          # a published film folder (CURRENT.json) or one generation folder
    mf = read_json(out_dir / "manifest.json")
    if (out_dir / "library.json").is_file():  # verify against the exact cast this generation was produced with
        library = read_json(out_dir / "library.json").get("characters", library)
    film = out_dir / mf["output"]["path"]
    checks: dict[str, dict] = {}

    def check(name, ok, **info):
        checks[name] = {"pass": bool(ok), **info}

    dec = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(film), "-f", "null", "-"], capture_output=True, text=True)
    check("decode", dec.returncode == 0, error=dec.stderr.strip()[-300:] or None)

    info = ffprobe(film)
    want = mf["film"]
    fps_num, fps_den = map(int, (info["video"]["fps"] or "0/1").split("/"))
    fps = fps_num / max(fps_den, 1)
    check("format", info["video"]["width"] == want["width"] and info["video"]["height"] == want["height"] and abs(fps - want["fps"]) < 0.01 and info["audio"] is not None,
          width=info["video"]["width"], height=info["video"]["height"], fps=round(fps, 3), frames=info["video"]["frames"], audio=info["audio"], bytes=film.stat().st_size)

    expected = mf["output"]["expected_duration"]
    check("duration", abs(info["duration"] - expected) <= 0.2, actual=round(info["duration"], 3), expected=expected)

    lines = mf["output"]["lines"]
    pcm, sr = _pcm(film)
    seg = lambda a, b: pcm[max(0, int(a * sr)):max(0, int(b * sr))]
    levels = [{"start": l["start"], "end": l["end"], "rms_dbfs": _dbfs(seg(l["start"], l["end"])), "text": l["text"][:50]} for l in lines]
    last_end = max((l["end"] for l in lines), default=0.0)
    check("speech", bool(lines) and all(l["rms_dbfs"] > SPEECH_DBFS for l in levels) and last_end <= info["duration"], lines=levels, last_line_end=last_end)

    gaps = []
    for a, b in zip(lines, lines[1:]):
        if b["start"] - a["end"] > 0.5:
            gaps.append({"start": round(a["end"] + 0.15, 2), "end": round(b["start"] - 0.15, 2), "rms_dbfs": _dbfs(seg(a["end"] + 0.15, b["start"] - 0.15))})
    speech_floor = min((l["rms_dbfs"] for l in levels), default=0)
    check("silence", all(g["rms_dbfs"] < speech_floor - 10 for g in gaps), gaps=gaps, quietest_line_dbfs=speech_floor)

    if mf["output"].get("srt"):
        srt = _srt(out_dir / mf["output"]["srt"])
        ok = len(srt) == len(lines) and all(abs(s[0] - l["start"]) < 0.01 and s[2] == l["text"] for s, l in zip(srt, lines)) and all(s[0] < s[1] for s in srt) \
            and all(x[0] <= y[0] for x, y in zip(srt, srt[1:]))
        check("subtitles", ok, entries=len(srt), lines=len(lines))

    stray = [n for n, k in (("film.srt", "srt"), ("film.jpg", "poster")) if not mf["output"].get(k) and (out_dir / n).exists()]
    expected = [n for n, k in (("film.srt", "srt"), ("film.jpg", "poster")) if mf["output"].get(k) and not (out_dir / n).is_file()]
    check("sidecars", not stray and not expected, stray=stray, missing=expected)

    lip = []
    for sc in mf["scenes"]:
        comp = out_dir / sc["evidence"]
        for sp in sc["speech"]:
            cues = _cues(comp, Path(sp["file"]).name)
            if not cues:
                lip.append({"scene": sc["id"], "file": sp["file"], "pass": False, "error": "no cue file"})
                continue
            mc = cues["mouthCues"]
            span = sum(c["end"] - c["start"] for c in mc) or 1
            open_frac = sum(c["end"] - c["start"] for c in mc if c["value"] in OPEN_SHAPES) / span
            ok = open_frac >= 0.35 and mc[-1]["value"] in CLOSED_SHAPES and abs(cues["metadata"]["duration"] - sp["duration_s"]) <= 0.15
            lip.append({"scene": sc["id"], "who": sp["who"], "pass": ok, "open_fraction": round(open_frac, 2), "shapes": len(mc),
                        "ends_closed": mc[-1]["value"] in CLOSED_SHAPES, "method": cues["metadata"].get("method")})
    check("lipsync", bool(lip) and all(x["pass"] for x in lip), lines=lip)

    import numpy as np

    anim = []
    for sc, off in zip(mf["scenes"], mf["output"]["scene_offsets"]):
        d = sc["duration"]
        frames = [_frame(film, off + d * f) for f in (0.2, 0.45, 0.7)]
        diffs = [float(np.mean(np.abs(a - b))) for a, b in zip(frames, frames[1:]) if a.size and a.size == b.size]
        anim.append({"scene": sc["id"], "mean_abs_diff": [round(x, 2) for x in diffs], "pass": bool(diffs) and max(diffs) > 1.0})
    check("animation", all(a["pass"] for a in anim), scenes=anim)

    cont, ok = {}, True
    for name, c in mf["cast"].items():
        entry = {"rig": c["rig"], "voice": c["voice"], "scenes": c["scenes"], "problems": []}
        if library and name in library:
            lib = library[name]
            if (lib.get("rig") or lib.get("species") or "narrator") != c["rig"] or lib.get("voice") != c["voice"]:
                entry["problems"].append("differs from library")
        for sc in mf["scenes"]:
            if sc["id"] not in c["scenes"]:
                continue
            voices = {sp["voice"] for sp in sc["speech"] if sp["who"] == name}
            if voices and voices != {c["voice"]}:
                entry["problems"].append(f"{sc['id']}: voices {sorted(voices)}")
            if c["rig"] not in ("narrator",):
                html = (out_dir / sc["evidence"] / "index.html").read_text(encoding="utf-8")
                if f'"{c["rig"]}"' not in html and f"'{c['rig']}'" not in html:
                    entry["problems"].append(f"{sc['id']}: rig {c['rig']!r} not in composition")
        ok &= not entry["problems"]
        cont[name] = entry
    check("continuity", ok, cast=cont, recurring=[n for n, c in cont.items() if len(c["scenes"]) > 1])

    if sheet and write:
        times = [off + sc["duration"] * 0.5 for sc, off in zip(mf["scenes"], mf["output"]["scene_offsets"])]
        sel = "+".join(f"eq(n\\,{int(t * want['fps'])})" for t in times)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(film), "-vf", f"select='{sel}',scale=640:-2,tile={len(times)}x1",
                        "-frames:v", "1", "-fps_mode", "passthrough", str(out_dir / "continuity.png")], capture_output=True)

    report = {"film": str(film), "pass": all(c["pass"] for c in checks.values()), "checks": checks}
    if write:
        write_json(out_dir / "verify.json", report)
    return report


def summary(report: dict) -> str:
    rows = [f"  {'PASS' if c['pass'] else 'FAIL'}  {name}" for name, c in report["checks"].items()]
    return "\n".join(rows + [f"  => {'ALL PASS' if report['pass'] else 'FAILED'}  ({report['film']})"])
