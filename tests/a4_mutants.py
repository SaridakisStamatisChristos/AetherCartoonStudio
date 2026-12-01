"""A4 negative controls: deterministic mutations of a REAL produced generation (never modified in place).

Each mutant copies the generation and changes exactly one thing; `EXPECT_FAIL[name]` lists the checks that must
FAIL for the intended reason (other checks may also fail). Used by tests/test_integration.py (real renders) and
docs/campaign-a/evidence/A4-calibrate.py (threshold calibration). Requires FFmpeg, numpy, soundfile.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from aethercartoon import renderer


def _ff(*args) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def _mf(d: Path) -> dict:
    return json.loads((d / "manifest.json").read_text(encoding="utf-8"))


def _copy(gen: Path, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(gen, dest)
    for f in ("verify.json", "continuity.png"):
        (dest / f).unlink(missing_ok=True)
    return dest


def _replace_audio(d: Path, wav: Path) -> None:
    tmp = d / "film.mut.mp4"
    _ff("-i", d / "film.mp4", "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", tmp)
    tmp.replace(d / "film.mp4")


def _film_pcm(d: Path, sr=48000):
    wav = d / "a.mut.wav"
    _ff("-i", d / "film.mp4", "-vn", "-ac", "1", "-ar", sr, "-c:a", "pcm_f32le", wav)
    x, _ = sf.read(str(wav), dtype="float64")
    wav.unlink()
    return x


def _write(d: Path, x, sr=48000) -> Path:
    wav = d / "a.mut.wav"
    sf.write(str(wav), np.clip(x, -1, 1).astype("float32"), sr, subtype="FLOAT")
    return wav


def _lines(d: Path) -> list[dict]:
    return _mf(d)["output"]["lines"]


def _clips(d: Path):
    """[(film_start_s, pcm48k, line)] from the generation's own source WAVs and compiled <audio> schedule."""
    mf, out = _mf(d), []
    for sc, off in zip(mf["scenes"], mf["output"]["scene_offsets"]):
        html = (d / sc["evidence"] / "index.html").read_text(encoding="utf-8")
        for sp in sc["speech"]:
            name = Path(sp["file"]).name
            m = re.search(rf'src="{re.escape(name)}" data-start="([\d.]+)"', html)
            wav = d / sc["evidence"] / name
            tmp = d / "c.mut.wav"
            _ff("-i", wav, "-ac", "1", "-ar", 48000, "-c:a", "pcm_f32le", tmp)
            x, _ = sf.read(str(tmp), dtype="float64")
            tmp.unlink()
            out.append((off + float(m.group(1)), x, sp))
    return out


# ------------------------------------------------------------------------------------------------- audio
def tone_gated(d):
    x = _film_pcm(d)
    t = np.arange(x.size) / 48000
    y = np.zeros_like(x)
    for ln in _lines(d):
        g = (t >= ln["start"]) & (t < ln["end"])
        y[g] = 0.1 * np.sin(2 * np.pi * 440 * t[g])
    _replace_audio(d, _write(d, y))


def tone_added(d):
    x = _film_pcm(d)
    t = np.arange(x.size) / 48000
    _replace_audio(d, _write(d, x + 0.02 * np.sin(2 * np.pi * 440 * t)))      # about -37 dBFS under the dialogue


def muted(d):
    _replace_audio(d, _write(d, np.zeros_like(_film_pcm(d))))


def shifted(d, seconds=0.12):
    x = _film_pcm(d)
    n = int(seconds * 48000)
    _replace_audio(d, _write(d, np.concatenate([np.zeros(n), x[:-n]])))


def swapped(d):
    """The first two lines' recordings exchange places (each at the other's start)."""
    x, clips = _film_pcm(d), _clips(d)
    (a0, ca, _), (b0, cb, _) = clips[0], clips[1]
    y = x.copy()
    for s, c in ((a0, ca), (b0, cb)):
        i = int(round(s * 48000)); y[i:i + c.size] -= c[: max(0, y.size - i)] * _gain(x, clips)
    for s, c in ((a0, cb), (b0, ca)):
        i = int(round(s * 48000)); seg = c[: max(0, y.size - i)]; y[i:i + seg.size] += seg * _gain(x, clips)
    _replace_audio(d, _write(d, y))


def _gain(x, clips):
    s, c, _ = clips[0]
    i = int(round(s * 48000))
    seg = x[i:i + c.size]
    return float(np.dot(seg, c[: seg.size]) / max(np.dot(c[: seg.size], c[: seg.size]), 1e-12))


def wrong_recording(d, wav: Path, line: int = 0):
    """Line `line` replaced by another recording (e.g. the same text in another voice)."""
    x, clips = _film_pcm(d), _clips(d)
    s, c, _ = clips[line]
    tmp = d / "w.mut.wav"
    _ff("-i", wav, "-ac", "1", "-ar", 48000, "-c:a", "pcm_f32le", tmp)
    w, _ = sf.read(str(tmp), dtype="float64"); tmp.unlink()
    g, i = _gain(x, clips), int(round(s * 48000))
    y = x.copy()
    y[i:i + c.size] -= c[: max(0, y.size - i)] * g
    seg = w[: max(0, y.size - i)]
    y[i:i + seg.size] += seg * g
    _replace_audio(d, _write(d, y))


# ------------------------------------------------------------------------------------------------- subtitles
def _srt_edit(d, fn):
    p = d / "film.srt"
    p.write_text(fn(p.read_text(encoding="utf-8")), encoding="utf-8")


def srt_end_later(d):
    def later(m):
        h, mi, s, ms = map(int, m.groups()); t = h * 3600000 + mi * 60000 + s * 1000 + ms + 400
        return f"--> {t // 3600000:02d}:{t // 60000 % 60:02d}:{t // 1000 % 60:02d},{t % 1000:03d}"
    _srt_edit(d, lambda s: re.sub(r"--> (\d+):(\d+):(\d+),(\d+)", later, s, count=1))


def srt_missing_entry(d):
    _srt_edit(d, lambda s: "\n\n".join(s.strip().split("\n\n")[1:]) + "\n")


def srt_text_changed(d):
    _srt_edit(d, lambda s: s.replace(_lines(d)[0]["text"], _lines(d)[0]["text"] + " (extra)", 1))


def srt_invalid_stamp(d):
    _srt_edit(d, lambda s: re.sub(r"(\d\d):(\d\d):(\d\d),(\d\d\d) -->", r"\1:\2:61,\4 -->", s, count=1))


def srt_deleted(d):
    (d / "film.srt").unlink()


# ------------------------------------------------------------------------------------------------- video
def frozen_pan(d):
    """One still frame (no mouth or body moves) with a slow pan: the camera moves, the actors are frozen."""
    mf = _mf(d)
    w, h, fps, dur = mf["film"]["width"], mf["film"]["height"], mf["film"]["fps"], mf["output"]["duration"]
    _ff("-ss", "0.5", "-i", d / "film.mp4", "-frames:v", "1", d / "still.png")
    _ff("-loop", "1", "-framerate", fps, "-t", dur, "-i", d / "still.png", "-i", d / "film.mp4",
        "-filter_complex", f"[0:v]scale={int(w * 1.2) // 2 * 2}:-2,crop={w}:{h}:x='t*{int(w * 0.2) / dur:.3f}':y=0,format=yuv420p[v]",
        "-map", "[v]", "-map", "1:a", "-r", fps, "-c:v", "libx264", "-crf", "18", "-c:a", "copy", d / "film.mut.mp4")
    (d / "still.png").unlink()
    (d / "film.mut.mp4").replace(d / "film.mp4")


def frozen(d):
    """Video frozen on its first frame for the whole film (frame count and audio intact)."""
    mf = _mf(d)
    _ff("-i", d / "film.mp4", "-vf", "select='eq(n\\,0)',loop=loop=-1:size=1:start=0,setpts=N/FRAME_RATE/TB",
        "-frames:v", mf["output"]["expected_frames"], "-r", mf["film"]["fps"], "-c:v", "libx264", "-crf", "18", "-an", d / "v.mut.mp4")
    _ff("-i", d / "v.mut.mp4", "-i", d / "film.mp4", "-map", "0:v", "-map", "1:a", "-c", "copy", d / "film.mut.mp4")
    (d / "v.mut.mp4").unlink()
    (d / "film.mut.mp4").replace(d / "film.mp4")


def truncated(d, seconds=1.0):
    dur = _mf(d)["output"]["duration"]
    _ff("-i", d / "film.mp4", "-t", f"{dur - seconds:.3f}", "-c", "copy", d / "film.mut.mp4")
    (d / "film.mut.mp4").replace(d / "film.mp4")


def wrong_fps(d):
    """Same frames re-timed to fps+1 (header and timestamps): duration and frame interval change."""
    fps = _mf(d)["film"]["fps"]
    _ff("-i", d / "film.mp4", "-vf", f"setpts=PTS*{fps}/{fps + 1}", "-r", fps + 1, "-c:v", "libx264", "-crf", "18", "-c:a", "copy", d / "film.mut.mp4")
    (d / "film.mut.mp4").replace(d / "film.mp4")


def video_from(d, other_film: Path):
    """Replace the video stream with another film's (e.g. a render whose mouths are disconnected from the cues)."""
    _ff("-i", other_film, "-i", d / "film.mp4", "-map", "0:v", "-map", "1:a", "-c", "copy", d / "film.mut.mp4")
    (d / "film.mut.mp4").replace(d / "film.mp4")


# ------------------------------------------------------------------------------------------------- evidence
def stale_cue_file(d):
    sc = _mf(d)["scenes"][0]
    src = next((d / sc["evidence"]).glob("*.cues.js"))
    shutil.copy2(src, src.with_name("zz_stale_000000000000000000000000.cues.js"))


def cues_delayed(d, seconds=0.3):
    """Every mouth shape of one line 0.3 s late (structure stays valid: contiguous, same length, ends closed)."""
    sc = _mf(d)["scenes"][0]
    p = sorted((d / sc["evidence"]).glob("*.cues.js"))[0]
    text = p.read_text(encoding="utf-8")
    m = re.search(r"=\s*(\{.*\})\s*;?\s*$", text, re.S)
    cues = json.loads(m.group(1))
    dur = cues["metadata"]["duration"]
    moved = [{"start": 0.0, "end": seconds, "value": "X"}]
    for c in cues["mouthCues"]:
        s, e = round(c["start"] + seconds, 4), round(min(c["end"] + seconds, dur), 4)
        if s < dur and e > s:
            moved.append({"start": s, "end": e, "value": c["value"]})
    moved[-1]["end"] = dur
    if moved[-1]["value"] not in "XA":
        moved.append({**moved[-1], "value": "X", "start": moved[-1]["end"] - 0.01}); moved[-2]["end"] = moved[-1]["start"]
    cues["mouthCues"] = moved
    p.write_text(text[: m.start(1)] + json.dumps(cues) + ";\n", encoding="utf-8")


def cue_backend_relabelled(d):
    """A5: every cue file claims the other backend (spectral <-> rhubarb); the manifest's lipsync record is unchanged."""
    for p in sorted(d.rglob("*.cues.js")):
        text = p.read_text(encoding="utf-8")
        m = re.search(r"=\s*(\{.*\})\s*;?\s*$", text, re.S)
        cues = json.loads(m.group(1))
        cues["metadata"]["method"] = "spectral" if cues["metadata"].get("method") == "rhubarb" else "rhubarb"
        p.write_text(text[: m.start(1)] + json.dumps(cues) + ";\n", encoding="utf-8")


def lipsync_record_claims_phonemes(d):
    """A5: the manifest claims a phoneme-based backend for a film whose cues were made by another one (or vice versa)."""
    mf = _mf(d)
    ls = mf["lipsync"]
    other = "spectral" if ls["selected"] == "rhubarb" else "rhubarb"
    ls.update(selected=other, phoneme_based=other == "rhubarb", fallback=None if other == "rhubarb" else "relabelled")
    (d / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")


def rig_changed(d):
    lib = json.loads((d / "library.json").read_text(encoding="utf-8"))
    name = next(n for n, c in lib["characters"].items() if c.get("rig") and n in _mf(d)["cast"])
    lib["characters"][name]["rig"] = "boy" if lib["characters"][name]["rig"] != "boy" else "girl"
    (d / "library.json").write_text(json.dumps(lib), encoding="utf-8")


def wrong_actor(d):
    """The manifest attributes the first line to another cast member."""
    mf = _mf(d)
    sp = mf["scenes"][0]["speech"][0]
    other = next(n for n in mf["cast"] if n != sp["who"])
    sp["who"] = other
    (d / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")


def manifest_corrupt(d):
    (d / "manifest.json").write_text('{"schema": 3, "output": ', encoding="utf-8")


def disconnected_mouth_film(gen: Path, work: Path, settings) -> Path:
    """Render the (single) scene again with every mouth cue replaced by one closed 'X' cue: the rendered mouths never
    open while the generation's evidence still says they do. Real HyperFrames render; returns a film-sized MP4."""
    mf = _mf(gen)
    if len(mf["scenes"]) != 1:
        raise ValueError("disconnected_mouth_film needs a single-scene generation")
    work = Path(work).resolve()    # A8: the renderer runs in `comp`; a relative -o path landed inside it (FFmpeg then found nothing)
    comp = work / "comp"
    if comp.exists():
        shutil.rmtree(comp)
    shutil.copytree(gen / mf["scenes"][0]["evidence"], comp)
    for p in comp.glob("*.cues.js"):
        text = p.read_text(encoding="utf-8")
        m = re.search(r"=\s*(\{.*\})\s*;?\s*$", text, re.S)
        cues = json.loads(m.group(1))
        cues["mouthCues"] = [{"start": 0.0, "end": cues["metadata"]["duration"], "value": "X"}]
        p.write_text(text[: m.start(1)] + json.dumps(cues) + ";\n", encoding="utf-8")
    raw, out = work / "raw.mp4", work / "disconnected.mp4"
    f = mf["film"]
    hfcache = work / "hfcache"
    subprocess.run([*renderer.command(settings), "render", "--fps", str(f["fps"]),
                    "--quality", f["quality"], "-o", str(raw), "."], cwd=comp, env=renderer.render_env(settings, settings.env(), hfcache), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
    _ff("-i", raw, "-vf", f"scale={f['width']}:{f['height']}:flags=lanczos,fps={f['fps']},format=yuv420p", "-an",
        "-c:v", "libx264", "-crf", "18", out)
    return out


def other_voice_recording(gen: Path, settings, line: int = 0) -> Path:
    """The same text as line `line`, synthesized by Kokoro with a different voice (a 'wrong voice' recording)."""
    from aethercartoon.tts import SpeechEngine

    sp = [s for sc in _mf(gen)["scenes"] for s in sc["speech"]][line]
    voice = "am_adam" if not sp["voice"].startswith("am_") else "af_sky"
    return SpeechEngine(settings).speak(sp["text"], voice).path


# --------------------------------------------------------------------------------------------- A8: sound effects
_SFX_TAG = re.compile(r'<audio id="(sound-\d+)"[^>]*?src="([^"]+)"[^>]*?data-start="([\d.]+)"[^>]*?data-volume="([\d.]+)"')


def _sfx(d: Path):
    """[(film_start_s, pcm48k, volume, scene_evidence_dir, clip_id, src)] of the compiled sound-effect clips."""
    mf, out = _mf(d), []
    for sc, off in zip(mf["scenes"], mf["output"]["scene_offsets"]):
        ev = d / sc["evidence"]
        for cid, src, start, vol in _SFX_TAG.findall((ev / "index.html").read_text(encoding="utf-8")):
            tmp = d / "s.mut.wav"
            _ff("-i", ev / src, "-ac", "1", "-ar", 48000, "-c:a", "pcm_f32le", tmp)
            x, _ = sf.read(str(tmp), dtype="float64")
            tmp.unlink()
            out.append((off + float(start), x, float(vol), ev, cid, src))
    return out


def has_sfx(d: Path) -> bool:
    mf = _mf(d)
    return any(_SFX_TAG.search((d / sc["evidence"] / "index.html").read_text(encoding="utf-8")) for sc in mf["scenes"])


def _sfx_edit(d, fn):
    """Film audio = fn(film audio, the first sound clip, film gain)."""
    x, s = _film_pcm(d), _sfx(d)
    g = _gain(x, _clips(d)) if _lines(d) else 1.0
    _replace_audio(d, _write(d, fn(x.copy(), s, g)))


def _add(y, at, clip, scale):
    i = int(round(at * 48000))
    seg = clip[: max(0, y.size - i)]
    y[i:i + seg.size] += scale * seg
    return y


def sfx_dropped(d):
    _sfx_edit(d, lambda y, s, g: _add(y, s[0][0], s[0][1], -g * s[0][2]))


def sfx_shifted(d, seconds=0.25):
    _sfx_edit(d, lambda y, s, g: _add(_add(y, s[0][0], s[0][1], -g * s[0][2]), s[0][0] + seconds, s[0][1], g * s[0][2]))


def sfx_quiet(d):
    """The first sound at a quarter of its level (-12 dB)."""
    _sfx_edit(d, lambda y, s, g: _add(y, s[0][0], s[0][1], -0.75 * g * s[0][2]))


def sfx_replaced(d):
    """The first sound replaced by another declared file (or a tone burst if the film has only one sound file)."""
    def fn(y, s, g):
        other = next((c for c in s if c[5] != s[0][5]), None)
        rep = other[1] if other else 0.3 * np.sin(2 * np.pi * 440 * np.arange(s[0][1].size) / 48000)
        return _add(_add(y, s[0][0], s[0][1], -g * s[0][2]), s[0][0], rep, g * s[0][2])
    _sfx_edit(d, fn)


def sfx_extra(d):
    """One more copy of the first sound, 1.5 s after it (no action asked for it)."""
    _sfx_edit(d, lambda y, s, g: _add(y, s[0][0] + 1.5, s[0][1], g * s[0][2]))


def sfx_clip_moved(d, seconds=0.3):
    """The composition's first sound clip starts 0.3 s later (film audio unchanged)."""
    _, _, _, ev, cid, _ = _sfx(d)[0]
    html = (ev / "index.html").read_text(encoding="utf-8")
    m = re.search(rf'(<audio id="{cid}"[^>]*?data-start=")([\d.]+)', html)
    (ev / "index.html").write_text(html[:m.start(2)] + f"{float(m.group(2)) + seconds:.2f}" + html[m.end(2):], encoding="utf-8")


def sfx_file_swapped(d):
    """The first sound clip's file bytes replaced (an undeclared recording under the declared name)."""
    _, x, _, ev, _, src = _sfx(d)[0]
    sf.write(str(ev / src), (0.3 * np.sin(2 * np.pi * 440 * np.arange(x.size) / 48000)).astype("float32"), 48000, subtype="PCM_16")


def sfx_undeclared_clip(d):
    """An extra sound clip in the composition, 1 s after the first one (no action step plays it)."""
    _, _, vol, ev, cid, src = _sfx(d)[0]
    html = (ev / "index.html").read_text(encoding="utf-8")
    m = re.search(rf'<audio id="{cid}"[^>]*?></audio>', html)
    tag = m.group(0)
    start = float(re.search(r'data-start="([\d.]+)"', tag).group(1))
    extra = tag.replace(f'id="{cid}"', 'id="sound-99"').replace(f'data-start="{start:.2f}"', f'data-start="{start + 1.0:.2f}"')
    (ev / "index.html").write_text(html[:m.end()] + "\n  " + extra + html[m.end():], encoding="utf-8")


SFX_MUTANTS = {"sfx_dropped": sfx_dropped, "sfx_shifted": sfx_shifted, "sfx_quiet": sfx_quiet, "sfx_replaced": sfx_replaced,
               "sfx_extra": sfx_extra, "sfx_clip_moved": sfx_clip_moved, "sfx_file_swapped": sfx_file_swapped,
               "sfx_undeclared_clip": sfx_undeclared_clip}


MUTANTS = {
    "tone_gated": tone_gated, "tone_added": tone_added, "muted": muted, "shifted": shifted, "swapped": swapped,
    "srt_end_later": srt_end_later, "srt_missing_entry": srt_missing_entry, "srt_text_changed": srt_text_changed,
    "srt_invalid_stamp": srt_invalid_stamp, "srt_deleted": srt_deleted,
    "frozen_pan": frozen_pan, "frozen": frozen, "truncated": truncated, "wrong_fps": wrong_fps,
    "stale_cue_file": stale_cue_file, "cues_delayed": cues_delayed, "rig_changed": rig_changed, "wrong_actor": wrong_actor,
    "cue_backend_relabelled": cue_backend_relabelled, "lipsync_record_claims_phonemes": lipsync_record_claims_phonemes,
    **SFX_MUTANTS,
}
EXPECT_FAIL = {
    "tone_gated": {"dialogue", "audio_mix"}, "tone_added": {"audio_mix"}, "muted": {"dialogue"}, "shifted": {"dialogue"},
    "swapped": {"dialogue"}, "wrong_recording": {"dialogue"},
    "srt_end_later": {"subtitles"}, "srt_missing_entry": {"subtitles"}, "srt_text_changed": {"subtitles"},
    "srt_invalid_stamp": {"subtitles"}, "srt_deleted": {"subtitles"},
    "frozen_pan": {"mouth", "motion"}, "frozen": {"mouth", "motion"}, "truncated": {"frames", "duration"}, "wrong_fps": {"frames"},
    "disconnected_mouth": {"mouth"},
    "stale_cue_file": {"cues"}, "cues_delayed": {"cues"}, "rig_changed": {"continuity"}, "wrong_actor": {"timeline"},
    "cue_backend_relabelled": {"cues"}, "lipsync_record_claims_phonemes": {"cues"},
    "sfx_dropped": {"sfx"}, "sfx_shifted": {"sfx"}, "sfx_quiet": {"sfx"}, "sfx_replaced": {"sfx"}, "sfx_extra": {"audio_mix"},
    "sfx_clip_moved": {"sfx"}, "sfx_file_swapped": {"sfx"}, "sfx_undeclared_clip": {"sfx"},
}


def make(gen: Path, dest: Path, name: str, *args) -> Path:
    d = _copy(gen, dest)
    (MUTANTS.get(name) or globals()[name])(d, *args)
    return d
