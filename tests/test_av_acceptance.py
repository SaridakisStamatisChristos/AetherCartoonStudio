"""A4 unit tests: independent audiovisual oracles on SYNTHETIC generations (no Kokoro, renderer or Chrome).

The fixture builder writes a complete schema-3 generation: screenplay + library snapshot, compiled composition
HTML (data-duration, <audio> schedule), timings.json, noise-burst 'speech' WAVs, mouth cues derived from each
WAV's envelope, an SRT and an AAC film muxed from the known schedule. Mutations then target one oracle at a time.
Needs FFmpeg (present in the CI unit job).
"""
import json
import math
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from aethercartoon import avaudio, avvisual, expect, pipeline, srt, tts
from aethercartoon import verify as V
from aethercartoon.config import AetherError
from aethercartoon.util import sha256_file, stable_hash

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg required")

FPS, W, H = 24, 640, 360
IDENTITY = {"model": "synthetic", "voices": "synthetic"}
LIB = {"mia": {"rig": "girl", "height": 600, "voice": "af_heart"}, "grandpa": {"rig": "grandpa", "height": 700, "voice": "am_michael"},
       "narrator": {"narrator": True, "voice": "bm_george"}}


def _speech(seed: int, seconds: float, sr: int = 24000) -> np.ndarray:
    """Syllable-like noise bursts (4 Hz envelope with pauses), distinct per seed."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * sr)) / sr
    env, at = np.zeros(t.size), 0.08
    while at < seconds - 0.2:                                  # irregular syllables and pauses (no periodicity)
        d = rng.uniform(0.08, 0.25)
        env += np.where((t >= at) & (t < at + d), np.sin(np.pi * np.clip((t - at) / d, 0, 1)) ** 2, 0)
        at += d + rng.uniform(0.03, 0.3)
    env[t > seconds - 0.12] = 0
    tone = np.sin(2 * np.pi * (140 + 30 * (seed % 5)) * t) * 0.5 + rng.standard_normal(t.size) * 0.5
    return (0.25 * env * tone).astype(np.float64)


def _cues(x: np.ndarray, sr: int, dur: float) -> list:
    hop = int(sr * 0.04)
    cues, t = [], 0.0
    for i in range(0, x.size, hop):
        v = "C" if np.sqrt(np.mean(x[i:i + hop] ** 2)) > 0.03 else "X"
        e = min(dur, round((i + hop) / sr, 2))
        if cues and cues[-1]["value"] == v:
            cues[-1]["end"] = e
        elif e > t:
            cues.append({"start": round(t, 2), "end": e, "value": v})
        t = e
    cues[-1]["end"] = dur
    if cues[-1]["value"] != "X":
        cues.append({"start": cues[-1]["end"] - 0.02, "end": dur, "value": "X"}); cues[-2]["end"] = cues[-1]["start"]
    return cues


def make_gen(root: Path, scenes, *, transition=("cut", 0.0), subtitles=True) -> Path:
    """scenes: [(id, duration_str, [(who, text, start, seconds)], captions)]"""
    gen = root / "gen"
    gen.mkdir(parents=True)
    sp = {"id": "syn", "output": {"width": W, "height": H, "fps": FPS, "quality": "draft"},
          "transition": {"kind": transition[0], **({"duration": transition[1]} if transition[0] != "cut" else {})},
          "subtitles": subtitles, "poster": False, "scenes": []}
    blend_f = round(Fraction(str(transition[1])) * FPS) if transition[0] != "cut" else 0
    m_scenes, srt_entries, offset_f, seed = [], [], 0, 1
    film_audio = []
    for sid, dur, lines, captions in scenes:
        chars = sorted({w for w, *_ in lines} | {"mia"})
        sp["scenes"].append({"id": sid, "characters": chars, "captions": captions,
                             "script": [{"who": w, "say": t} for w, t, *_ in lines] or [{"who": "mia", "do": ["wave"]}]})
        ev = gen / "scenes" / sid
        ev.mkdir(parents=True)
        audio_tags, t_lines, speech = [], [], []
        frames = math.ceil(Fraction(dur) * FPS)
        track = np.zeros(int(round(frames / FPS * 24000)))
        for who, text, start, secs in lines:
            x = _speech(seed, secs); seed += 1
            lib = LIB[who]
            key = tts.speech_key(text, lib["voice"], 1.0, "en-us", IDENTITY)
            name = f"{who}-{key[:24]}.wav"
            sf.write(str(ev / name), x, 24000, subtype="PCM_16")
            x = sf.read(str(ev / name))[0]
            length = x.size / 24000
            audio_tags.append(f'<audio id="voice-{name[:-4]}" class="clip" src="{name}" data-start="{start:.2f}" data-duration="{length:.2f}"></audio>')
            t_lines.append({"start": start, "end": start + length, "text": text})
            speech.append({"who": who, "voice": lib["voice"], "key": key, "file": f"voice/{name}", "sha256": sha256_file(ev / name), "text": text})
            cue = {"metadata": {"soundFile": name, "duration": round(length, 2), "method": "synthetic", "text": text},
                   "mouthCues": _cues(x, 24000, round(length, 2))}
            (ev / f"{name[:-4].replace('-', '_')}.cues.js").write_text(f"window.VOICE_CUES = {{}};\nwindow.VOICE_CUES['k'] = {json.dumps(cue)};\n", encoding="utf-8")
            a = int(round(start * 24000)); track[a:a + x.size] += x[: track.size - a]
            srt_entries.append((offset_f / FPS + start, offset_f / FPS + start + length, text))
        (ev / "index.html").write_text(f'<!doctype html><html><body><div id="stage" data-composition-id="{sid}" data-start="0" '
                                       f'data-duration="{dur}" data-width="1920" data-height="1080">{"".join(audio_tags)}</div></body></html>', encoding="utf-8")
        (ev / "timings.json").write_text(json.dumps({"duration": float(dur), "lines": t_lines}), encoding="utf-8")
        film_audio.append(track)
        m_scenes.append({"id": sid, "evidence": f"scenes/{sid}", "speech": speech})
        offset_f += frames - blend_f
    total = offset_f + blend_f
    mix = np.zeros(int(round(total / FPS * 24000)))      # native clip rate; FFmpeg resamples to 48 kHz like the renderer
    b = int(round(blend_f / FPS * 24000))
    pos = 0
    for i, tr in enumerate(film_audio):
        tr = tr.copy()
        if b and i > 0:
            tr[:b] *= np.linspace(0, 1, b, endpoint=False)
        if b and i < len(film_audio) - 1:
            tr[-b:] *= np.linspace(1, 0, b, endpoint=False)
        mix[pos:pos + tr.size] += tr[: mix.size - pos]
        pos += tr.size - b
    sf.write(str(root / "mix.wav"), mix, 24000, subtype="FLOAT")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={W}x{H}:rate={FPS}", "-i", str(root / "mix.wav"),
                    "-frames:v", str(total), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-b:a", "192k", "-ac", "2", "-ar", "48000", "-shortest", str(gen / "film.mp4")], check=True)
    if subtitles:
        srt.write(gen / "film.srt", srt_entries)
    (gen / "screenplay.json").write_text(json.dumps(sp), encoding="utf-8")
    (gen / "library.json").write_text(json.dumps({"characters": LIB}), encoding="utf-8")
    mf = {"schema": 3, "film": {"id": "syn", "width": W, "height": H, "fps": FPS, "quality": "draft", "overrides": {}},
          "output": {"path": "film.mp4", "srt": "film.srt" if subtitles else None, "poster": None, "expected_frames": total},
          "scenes": m_scenes, "cast": {}, "provenance": {"tts": IDENTITY}}
    (gen / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")
    return gen


TWO = [("a", "3.5", [("mia", "Hello there.", 0.5, 1.2), ("grandpa", "Hi, Mia.", 2.0, 1.0)], True),
       ("b", "2.9", [("narrator", "Later.", 0.4, 0.9)], False)]


@pytest.fixture(scope="module")
def gen(tmp_path_factory):
    return make_gen(tmp_path_factory.mktemp("syn"), TWO, transition=("fade", 0.5))


def _mut(gen, tmp_path) -> Path:
    d = tmp_path / "mut"
    shutil.copytree(gen, d)
    return d


def _audio(d: Path, fn) -> None:
    x, sr = sf.read(str(d.parent / "mix.wav") if (d.parent / "mix.wav").is_file() else str(d / "../mix.wav"))
    y = fn(x.copy(), sr)
    sf.write(str(d / "m.wav"), y, sr, subtype="FLOAT")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d / "film.mp4"), "-i", str(d / "m.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000", str(d / "f.mp4")], check=True)
    (d / "f.mp4").replace(d / "film.mp4")


def _dialogue(d: Path):
    mf = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    exp = expect.build(d, mf)
    clips = {ln.clip_src: avaudio.decode(ln.wav) for ln in exp.lines if ln.wav}
    return exp, avaudio.check_dialogue(exp, avaudio.decode(d / "film.mp4"), clips)


# ------------------------------------------------------------------------------------------ expected schedule
def test_frame_arithmetic_is_exact():
    assert expect.scene_frames(Fraction("10.6"), 24) == 255           # observed HyperFrames render: 255 frames
    assert expect.scene_frames(Fraction("2.9"), 24) == 70
    assert expect.scene_frames(Fraction("38.3"), 30) == 1149          # float 38.3*30 = 1148.999...: no off-by-one
    assert pipeline.scene_frames(38.3, 30) == 1149 and pipeline.scene_frames(9.0, 24) == 216


def test_expected_schedule_from_authored_timeline(gen):
    mf = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
    exp = expect.build(gen, mf)
    assert exp.problems == []
    assert [s.frames for s in exp.scenes] == [84, 70] and exp.blend_frames == 12 and exp.frames == 84 + 70 - 12
    assert exp.scenes[1].offset_frames == 72
    assert [ln.who for ln in exp.lines] == ["mia", "grandpa", "narrator"] and exp.lines[2].narrator
    assert exp.lines[2].start == pytest.approx(72 / 24 + 0.4)


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: _edit_json(d / "scenes/a/timings.json", lambda t: t["lines"][0].update(text="Goodbye.")), "compiled text"),
    (lambda d: _edit_json(d / "manifest.json", lambda m: m["scenes"][0]["speech"][0].update(who="grandpa")), "is not 'mia'"),
    (lambda d: _edit_json(d / "manifest.json", lambda m: m["scenes"][0]["speech"][0].update(voice="af_sky")), "library voice"),
    (lambda d: _edit_json(d / "library.json", lambda m: m["characters"]["mia"].update(voice="af_sky")), "speech key"),
    (lambda d: _edit_json(d / "scenes/a/timings.json", lambda t: t["lines"][0].update(end=t["lines"][0]["end"] + 0.3)), "WAV length"),
    (lambda d: _edit_json(d / "scenes/a/timings.json", lambda t: t.update(duration=3.0)), "data-duration"),
    (lambda d: _edit_text(d / "scenes/a/index.html", lambda s: s.replace('data-start="0.50"', 'data-start="0.80"')), "<audio> starts"),
    (lambda d: _edit_text(d / "scenes/a/index.html", lambda s: s.replace("</div>", '<audio src="music.mp3" data-start="0" data-duration="3"></audio></div>')), "music is not supported"),
    (lambda d: next((d / "scenes/a").glob("mia-*.wav")).unlink(), "not in the generation"),
    (lambda d: _edit_bytes(next((d / "scenes/a").glob("grandpa-*.wav"))), "digest"),
])
def test_schedule_mismatches_are_reported(gen, tmp_path, mutate, needle):
    d = _mut(gen, tmp_path)
    mutate(d)
    exp = expect.build(d, json.loads((d / "manifest.json").read_text(encoding="utf-8")))
    assert any(needle in p for p in exp.problems), exp.problems


def test_legacy_manifest_is_not_verifiable(gen, tmp_path):
    d = _mut(gen, tmp_path)
    _edit_json(d / "manifest.json", lambda m: m.update(schema=2))
    with pytest.raises(expect.LegacyManifest):
        expect.build(d, json.loads((d / "manifest.json").read_text(encoding="utf-8")))


def _edit_json(p: Path, fn):
    data = json.loads(p.read_text(encoding="utf-8"))
    fn(data)
    p.write_text(json.dumps(data), encoding="utf-8")


def _edit_text(p: Path, fn):
    p.write_text(fn(p.read_text(encoding="utf-8")), encoding="utf-8")


def _edit_bytes(p: Path):
    b = bytearray(p.read_bytes()); b[-10] ^= 0xFF; p.write_bytes(bytes(b))


# ------------------------------------------------------------------------------------------ acoustic oracle
def test_dialogue_and_mix_pass_on_correct_audio_including_fade(gen):
    exp, (dlg, mix) = _dialogue(gen)
    assert dlg["status"] == "PASS", dlg
    assert mix["status"] == "PASS", mix
    assert all(ln["ncc"] > 0.99 and abs(ln["lag_ms"]) <= 1 for ln in dlg["lines"])


@pytest.mark.parametrize("name,fn,dialogue,mix", [
    ("gated tone (AC-08)", lambda x, sr: _gated_tone(x, sr), "FAIL", "FAIL"),
    ("added tone", lambda x, sr: x + 0.01 * np.sin(2 * np.pi * 440 * np.arange(x.size) / sr), None, "FAIL"),
    ("muted", lambda x, sr: x * 0, "FAIL", None),
    ("shifted 80 ms", lambda x, sr: np.concatenate([np.zeros(int(0.08 * sr)), x[: -int(0.08 * sr)]]), "FAIL", "FAIL"),
    ("line 2 at -6 dB", lambda x, sr: _scale(x, sr, 2.0, 3.0, 0.5), "FAIL", "FAIL"),
    ("swapped lines", lambda x, sr: _swap(x, sr), "FAIL", "FAIL"),
])
def test_audio_counterexamples_fail(gen, tmp_path, name, fn, dialogue, mix):
    d = _mut(gen, tmp_path)
    shutil.copy(gen.parent / "mix.wav", tmp_path / "mix.wav")
    _audio(d, fn)
    _, (dlg, mx) = _dialogue(d)
    if dialogue:
        assert dlg["status"] == dialogue, (name, dlg)
    if mix:
        assert mx["status"] == mix, (name, mx)


def _gated_tone(x, sr):
    t = np.arange(x.size) / sr
    y = np.zeros_like(x)
    for a, b in ((0.5, 1.7), (2.0, 3.0), (3.4, 4.3)):
        g = (t >= a) & (t < b); y[g] = 0.1 * np.sin(2 * np.pi * 440 * t[g])
    return y


def _scale(x, sr, a, b, k):
    y = x.copy(); y[int(a * sr):int(b * sr)] *= k
    return y


def _swap(x, sr):
    a, b = x[int(0.5 * sr):int(1.5 * sr)].copy(), x[int(2.0 * sr):int(3.0 * sr)].copy()
    y = x.copy(); y[int(0.5 * sr):int(1.5 * sr)] = b; y[int(2.0 * sr):int(3.0 * sr)] = a
    return y


def test_simultaneous_lines_are_compared_with_their_mix(tmp_path):
    g = make_gen(tmp_path, [("t", "3.0", [("mia", "Wow!", 0.5, 1.0), ("grandpa", "Beautiful.", 0.7, 1.1)], False)])
    _, (dlg, mix) = _dialogue(g)
    assert dlg["status"] == "PASS" and mix["status"] == "PASS", (dlg, mix)


def test_dialogue_free_film_expects_silence(tmp_path):
    g = make_gen(tmp_path / "s", [("q", "2.5", [], False)])
    exp, (dlg, mix) = _dialogue(g)
    assert dlg["status"] == "NOT_APPLICABLE" and mix["status"] == "PASS" and mix["expected_silence"]
    shutil.copy(tmp_path / "s" / "mix.wav", tmp_path / "mix.wav")
    d = tmp_path / "mut"; shutil.copytree(g, d)
    _audio(d, lambda x, sr: x + 0.02 * np.sin(2 * np.pi * 220 * np.arange(x.size) / sr))
    _, (_, mix2) = _dialogue(d)
    assert mix2["status"] == "FAIL"


def test_best_ncc_finds_lag():
    rng = np.random.default_rng(3)
    x = rng.standard_normal(4000)
    y = np.concatenate([np.zeros(1000 + 37), x, np.zeros(1000)])
    ncc, lag = avaudio.best_ncc(y, x, 1000, 400)
    assert ncc > 0.999 and lag == 37


# ------------------------------------------------------------------------------------------ subtitles
def test_srt_orders_simultaneous_lines_and_keeps_line_breaks(tmp_path):
    p = tmp_path / "a.srt"
    srt.write(p, [(5.18, 5.95, "Wow!"), (4.78, 5.93, "Beautiful.\n\nReally."), (0.6, 2.33, "One.")])
    got, problems = srt.parse(p.read_text(encoding="utf-8"))
    assert problems == [] and [g["text"] for g in got] == ["One.", "Beautiful.\nReally.", "Wow!"] and [g["index"] for g in got] == [1, 2, 3]


@pytest.mark.parametrize("edit,needle", [
    (lambda s: s.replace("00:00:01,700", "00:00:03,700"), "end"),                       # AC-13: end time only
    (lambda s: s.split("\n\n", 1)[1], "entries"),
    (lambda s: s.replace("Hello there.", "Hello."), "text"),
    (lambda s: s.replace("00:00:00,500 -->", "00:00:61,500 -->"), "bad timing"),
    (lambda s: s.replace("1\n00:00:00", "7\n00:00:00"), "numbered"),
    (lambda s: s.replace("00:00:04,300", "00:00:09,300"), "after the"),
])
def test_srt_counterexamples(tmp_path, edit, needle):
    exp = [(0.5, 1.7, "Hello there."), (2.0, 3.0, "Hi."), (3.4, 4.3, "Later.")]
    p = tmp_path / "a.srt"
    srt.write(p, exp)
    assert srt.compare(p, exp, 5.0)["status"] == "PASS"
    p.write_text(edit(p.read_text(encoding="utf-8")), encoding="utf-8")
    res = srt.compare(p, exp, 5.0)
    assert res["status"] == "FAIL" and any(needle in x for x in res["problems"]), res


# ------------------------------------------------------------------------------------------ frames / cues
class _Exp:
    def __init__(self, frames, fps=24, exact=True):
        self.frames, self.fps, self.blend_exact = frames, fps, exact


@pytest.mark.parametrize("pts,expected,status", [
    ([i * 512 for i in range(216)], 216, "PASS"),
    ([i * 512 for i in range(215)], 216, "FAIL"),                           # one frame short (AC-16)
    ([i * 512 for i in range(100)] + [i * 512 + 100 for i in range(100, 216)], 216, "FAIL"),   # timestamp jump
    ([i * 491 for i in range(216)], 216, "FAIL"),                           # 25 fps cadence in a 24 fps film
])
def test_frame_timing(pts, expected, status):
    res = V._check_frames([(p, str(i)) for i, p in enumerate(pts)], 12288, _Exp(expected))
    assert res["status"] == status, res
    assert V._check_frames([(p, "same") for p in pts], 12288, _Exp(expected))["longest_identical_run_s"] == pytest.approx(len(pts) / 24, abs=1e-3)


def test_cue_audio_agreement_detects_displacement():
    x = _speech(4, 2.0, 16000)
    cues = _cues(x, 16000, 2.0)
    ok = V.cue_audio_agreement(x, 16000, cues)
    late = [{**c, "start": min(2.0, c["start"] + 0.3), "end": min(2.0, c["end"] + 0.3)} for c in cues]
    bad = V.cue_audio_agreement(x, 16000, [{"start": 0, "end": 0.3, "value": "X"}] + [c for c in late if c["end"] > c["start"]])
    assert ok["phi"] > 0.8 and abs(ok["peak_lag_s"]) <= 0.04
    assert abs(bad["peak_lag_s"] - 0.3) <= 0.06 and bad["phi"] < ok["phi"]
    # the reported far lag is where best_far_phi was found (A7: the message used to print peak_lag_s, inside +-0.15 s)
    assert abs(bad["best_far_lag_s"]) > V.CUE_PEAK_LAG_S and abs(bad["best_far_lag_s"] - 0.3) <= 0.06


@pytest.mark.parametrize("edit,needle", [
    (lambda c: c["mouthCues"].__setitem__(1, {**c["mouthCues"][1], "start": c["mouthCues"][1]["start"] + 0.01}), "gap/overlap"),
    (lambda c: c["mouthCues"][-1].update(value="C"), "open shape"),
    (lambda c: c["mouthCues"][0].update(value="Q"), "unknown shape"),
    (lambda c: c["metadata"].update(soundFile="other.wav"), "made from"),
    (lambda c: c["metadata"].update(duration=9.0), "cue length"),
    (lambda c: c["metadata"].update(text="Something else."), "cue text"),
])
def test_cue_structure_counterexamples(gen, tmp_path, edit, needle):
    d = _mut(gen, tmp_path)
    p = sorted((d / "scenes/a").glob("mia_*.cues.js"))[0]
    text = p.read_text(encoding="utf-8")
    head, body = text.split("window.VOICE_CUES['k'] = ")
    cues = json.loads(body.rstrip().rstrip(";"))
    edit(cues)
    p.write_text(head + "window.VOICE_CUES['k'] = " + json.dumps(cues) + ";\n", encoding="utf-8")
    exp = expect.build(d, json.loads((d / "manifest.json").read_text(encoding="utf-8")))
    clips = {ln.clip_src: avaudio.decode(ln.wav) for ln in exp.lines if ln.wav}
    res = V._check_cues(exp, clips)
    assert res["status"] == "FAIL"
    assert any(needle in pr for ln in res["lines"] for pr in ln.get("problems", [])), res


def test_stale_cue_file_fails_and_narrator_without_cues_is_na(gen, tmp_path):
    d = _mut(gen, tmp_path)
    exp = expect.build(d, json.loads((d / "manifest.json").read_text(encoding="utf-8")))
    clips = {ln.clip_src: avaudio.decode(ln.wav) for ln in exp.lines if ln.wav}
    for f in (d / "scenes/b").glob("*.cues.js"):
        f.unlink()                                                   # narrator: no mouth cues -> N/A
    res = V._check_cues(exp, clips)
    assert res["status"] == "PASS", res
    shutil.copy(next((d / "scenes/a").glob("mia_*.cues.js")), d / "scenes/a/zz_stale.cues.js")
    assert V._check_cues(exp, clips)["status"] == "FAIL"


# ------------------------------------------------------------------------------------------ visual oracle (synthetic probe)
def _visual_case(tmp_path, *, mieng_fn, render_fn, pose_fn=lambda t: {"batR": 0.0}, face_w=200.0, visible=True, narrator=False,
                 zoom_fn=lambda t: 1.0, drift_fn=lambda t: 0.0, limbs_fn=None):
    """One scene, one line by mia (or the narrator) from 0.5 to 2.5 s; synthetic probe + synthetic rendered frames."""
    who = "narrator" if narrator else "mia"
    g = make_gen(tmp_path, [("v", "4.0", [(who, "Hello there, Grandpa.", 0.5, 2.0)], False)])
    exp = expect.build(g, json.loads((g / "manifest.json").read_text(encoding="utf-8")))
    sc = exp.scenes[0]
    plan = avvisual.ScenePlan(exp, sc)
    name = exp.lines[0].clip_src
    samples = []
    for k in plan.frames:
        t = k / FPS
        fw = face_w * zoom_fn(t)
        face = [800.0, 300.0, fw, fw]
        d = drift_fn(t)                       # the mouth moves inside the face box (a lean / head tilt)
        mouth = [800 + fw * 0.35, 300 + fw * 0.7 + d, fw * 0.3, fw * 0.1]
        samples.append({"t": t, "caption": None, "chars": [{"host": "mia", "visible": visible, "face": face, "mouth": mouth,
                                                             "mouth_origin": [800 + fw * 0.5, 300 + fw * 0.75 + d],
                                                             "body": [700.0, 250.0, 400.0, 700.0], "mieng": mieng_fn(t), "pose": pose_fn(t),
                                                             **({"limbs": limbs_fn(t)} if limbs_fn else {})}]})
    probe = {"sequences": [{"rig": "girl", "host": "mia", "steps": [{"name": "speakCues", "start": 0.5, "sound": name, "duration": 2.5}]}],
             "samples": samples}
    req, index = avvisual.requests_for(exp, {"v": plan}, {"v": probe})
    crops = {}
    for n, boxes in req.items():
        img = render_fn(n / FPS)
        crops[n] = [img[y:y + h, x:x + w].astype(float) for x, y, w, h in boxes]
    mouth = avvisual.check_mouth(exp, {"v": plan}, {"v": probe}, crops, index, {})
    motion = avvisual.check_motion(exp, {"v": plan}, {"v": probe}, crops, index, {})
    return mouth, motion


def _frame(open_amount: float, arm: float = 0.0, pan: float = 0.0, zoom: float = 1.0, drift: float = 0.0) -> np.ndarray:
    """A synthetic 640x360 frame: textured face with a mouth whose height follows open_amount, an arm at angle `arm`.
    `zoom` scales the face about its top-left corner (800, 300) in composition pixels, like a camera push-in."""
    yy, xx = np.mgrid[0:H, 0:W]
    ox, oy = 800 / 3, 300 / 3
    u, v = (xx - ox - pan) / zoom, (yy - oy) / zoom                                   # face coordinates
    img = (100 + 40 * np.sin(u / 7.0) * np.cos(v / 9.0)).astype(float)               # rigid pan: everything moves by +pan
    h = 1 + 6 * open_amount
    img[(abs(u - 200 / 3 * 0.5) < 8) & (abs(v - (200 * 0.75 + drift) / 3) < h)] = 20
    ax = int(300 + 50 * math.cos(arm) + pan); ay = int(270 + 30 * math.sin(arm))            # on the body, below the face
    img[max(0, ay - 15):ay + 15, max(0, ax - 15):ax + 15] = 240
    return img


def test_mouth_follows_rig_passes_and_disconnected_fails(tmp_path):
    talk = lambda t: max(0.0, math.sin(2 * math.pi * 3 * t)) if 0.6 < t < 2.3 else 0.0
    mouth, _ = _visual_case(tmp_path / "a", mieng_fn=talk, render_fn=lambda t: _frame(talk(t)))
    assert mouth["status"] == "PASS", mouth
    frozen, _ = _visual_case(tmp_path / "b", mieng_fn=talk, render_fn=lambda t: _frame(0.0))          # AC-07: mouth never opens
    assert frozen["status"] == "FAIL", frozen
    panned, _ = _visual_case(tmp_path / "c", mieng_fn=talk, render_fn=lambda t: _frame(0.0, pan=12 * t))  # frozen face, camera pans
    assert panned["status"] == "FAIL", panned


def test_mouth_follows_through_camera_zoom(tmp_path):
    """a-day-out holdout finding: the camera pushes in during a line (face box 257 -> 470 px). A fixed-size ROI then
    compared differently scaled content; the ROI is face-relative and resampled to one size."""
    talk = lambda t: max(0.0, math.sin(2 * math.pi * 3 * t)) if 0.6 < t < 2.3 else 0.0
    zoom = lambda t: 1.0 + 0.8 * min(1.0, max(0.0, (t - 0.5) / 1.0))
    ok, _ = _visual_case(tmp_path / "a", mieng_fn=talk, render_fn=lambda t: _frame(talk(t), zoom=zoom(t)), zoom_fn=zoom)
    assert ok["status"] == "PASS", ok
    frozen, _ = _visual_case(tmp_path / "b", mieng_fn=talk, render_fn=lambda t: _frame(0.0, zoom=zoom(t)), zoom_fn=zoom)
    assert frozen["status"] == "FAIL", frozen


def test_mouth_roi_follows_the_mouth_group_while_the_speaker_leans(tmp_path, monkeypatch):
    """A8 / NEW-A7-03 (2-minute fixture, dr_lee leaning): the mouth moved ~0.03 face widths inside the face box, so a
    face-anchored ROI slid off it and a correctly animated line measured r 0.795. The ROI now follows the probed origin
    of the rig's mouth group; a frozen mouth during the same lean must still fail."""
    talk = lambda t: max(0.0, math.sin(2 * math.pi * 3 * t)) if 0.6 < t < 2.3 else 0.0
    lean = lambda t: 15.0 * math.sin(2 * math.pi * 1.1 * t)               # composition px; the face box does not move
    case = lambda d, fn: _visual_case(tmp_path / d, mieng_fn=talk, render_fn=fn, drift_fn=lean)[0]
    ok = case("a", lambda t: _frame(talk(t), drift=lean(t)))
    assert ok["status"] == "PASS", ok
    assert case("b", lambda t: _frame(0.0, drift=lean(t)))["status"] == "FAIL"
    assert case("c", lambda t: _frame(0.0, drift=lean(t), pan=12 * t))["status"] == "FAIL"
    monkeypatch.setattr(avvisual, "MOUTH_ANCHOR", "face")                  # the A4-A7 anchor reproduces the failure
    old = case("d", lambda t: _frame(talk(t), drift=lean(t)))
    assert old["status"] == "FAIL" and old["lines"][0]["r"] < ok["lines"][0]["r"], (old, ok)


def test_closed_references_are_near_the_lines_minimum_opening(tmp_path, monkeypatch):
    """A8 / NEW-A8-03 (edited 2-minute fixture lines with a pause): the mouth rested half-open between syllables and
    closed fully only at the end. The lowest-opening QUARTER then included half-open frames, so identical mouth states
    were measured against different references (r 0.76 on a correct line). References must be near the minimum.
    (The synthetic cue file does not match this mouth curve, so only the rig-following verdict is asserted here.)"""
    talk = lambda t: 0.0 if t >= 2.2 else 0.36 + 0.5 * max(0.0, math.sin(2 * math.pi * 3 * t))
    follows = lambda res: not any("does not follow the rig" in p for p in res["lines"][0]["problems"])
    ok, _ = _visual_case(tmp_path / "a", mieng_fn=talk, render_fn=lambda t: _frame(talk(t)))
    assert follows(ok) and ok["lines"][0]["r"] >= 0.95, ok
    for d, level in (("b", 0.0), ("c", 0.36)):                              # frozen closed / frozen half-open
        frozen, _ = _visual_case(tmp_path / d, mieng_fn=talk, render_fn=lambda t, x=level: _frame(x))
        assert frozen["status"] == "FAIL" and not follows(frozen), frozen
    monkeypatch.setattr(avvisual, "CLOSED_POLICY", "quarter")              # the A4-A8-slice-1 rule reproduces the failure
    old, _ = _visual_case(tmp_path / "d", mieng_fn=talk, render_fn=lambda t: _frame(talk(t)))
    assert not follows(old) and old["lines"][0]["r"] < 0.8, old


def test_probe_host_ids_map_back_to_cast_names():
    from aethercartoon import probe
    assert probe.cast_name("dr-lee") == "dr_lee" and probe.cast_name("mia") == "mia"


def test_mouth_not_measurable_is_never_pass(tmp_path):
    talk = lambda t: max(0.0, math.sin(2 * math.pi * 3 * t))
    small, _ = _visual_case(tmp_path / "a", mieng_fn=talk, render_fn=lambda t: _frame(talk(t)), face_w=12.0)
    assert small["status"] == "UNVERIFIED", small
    hidden, _ = _visual_case(tmp_path / "b", mieng_fn=talk, render_fn=lambda t: _frame(talk(t)), visible=False)
    assert hidden["status"] == "NOT_APPLICABLE", hidden
    narrator, _ = _visual_case(tmp_path / "c", mieng_fn=talk, render_fn=lambda t: _frame(talk(t)), narrator=True)
    assert narrator["status"] == "NOT_APPLICABLE", narrator
    still_dom, _ = _visual_case(tmp_path / "d", mieng_fn=lambda t: 0.1, render_fn=lambda t: _frame(0.1))
    assert still_dom["status"] == "FAIL" and "barely moves" in still_dom["lines"][0]["problems"][0]


def test_motion_static_shot_moving_and_frozen(tmp_path):
    arm = lambda t: 2.5 * math.sin(2 * math.pi * 0.4 * t)
    pose = lambda t: {"batR": 60 * math.sin(2 * math.pi * 0.4 * t)}
    _, moving = _visual_case(tmp_path / "a", mieng_fn=lambda t: 0.0, render_fn=lambda t: _frame(0, arm(t)), pose_fn=pose)
    assert moving["status"] == "PASS", moving
    _, frozen = _visual_case(tmp_path / "b", mieng_fn=lambda t: 0.0, render_fn=lambda t: _frame(0, 0.0, pan=20 * t), pose_fn=pose)
    assert frozen["status"] == "FAIL", frozen                           # frozen actor, moving camera
    _, static = _visual_case(tmp_path / "c", mieng_fn=lambda t: 0.0, render_fn=lambda t: _frame(0, 0.0), pose_fn=lambda t: {"batR": 1.0})
    assert static["status"] == "NOT_APPLICABLE" and "static" in static["scenes"][0]["reason"], static   # intentional static shot


THIN_PIVOT, THIN_LEN = (300, 270), 25          # frame pixels (composition / 3)


def _thin_arm_end(deg: float, pan: float = 0.0):
    a = math.radians(deg)
    return THIN_PIVOT[0] + pan + THIN_LEN * math.sin(a), THIN_PIVOT[1] + THIN_LEN * math.cos(a)


def _thin_frame(deg: float, pan: float = 0.0) -> np.ndarray:
    """Textured frame with a 2-px arm (25 px long) hanging from a pivot and swung by `deg` (a small character's arm)."""
    yy, xx = np.mgrid[0:H, 0:W]
    img = (100 + 40 * np.sin((xx - pan) / 7.0) * np.cos(yy / 9.0)).astype(float)
    x1, y1 = _thin_arm_end(deg, pan)
    for i in range(41):
        x, y = THIN_PIVOT[0] + pan + (x1 - THIN_PIVOT[0] - pan) * i / 40, THIN_PIVOT[1] + (y1 - THIN_PIVOT[1]) * i / 40
        img[int(y) - 1:int(y) + 1, int(x) - 1:int(x) + 1] = 240
    return img


def _thin_limbs(deg: float) -> dict:
    """The probe's armR box (composition pixels, like getBoundingClientRect) of the arm at `deg`."""
    x1, y1 = _thin_arm_end(deg)
    x0, y0 = THIN_PIVOT
    lx, ly, hx, hy = min(x0, x1) - 1, min(y0, y1) - 1, max(x0, x1) + 1, max(y0, y1) + 1
    return {"armR": [lx * 3, ly * 3, (hx - lx) * 3, (hy - ly) * 3]}


def test_motion_thin_limb_swing_is_measured_on_the_limb(tmp_path, monkeypatch):
    """A9 / NEW-A8-05: a small character whose only motion is a thin arm swing. On the whole-body box the change is
    diluted below the thresholds (the A8 false FAIL); measured on the probe's arm box it passes. A frozen film and a
    frozen film under a camera pan still FAIL with the limb measurement."""
    swing = lambda t: 28 * math.sin(2 * math.pi * 0.45 * t)
    pose = lambda t: {"batR": swing(t), "cangR": 0.3 * swing(t)}
    limbs = lambda t: _thin_limbs(swing(t))
    monkeypatch.setattr(avvisual, "MOTION_REGION", "body")
    _, body = _visual_case(tmp_path / "a", mieng_fn=lambda t: 0.0, render_fn=lambda t: _thin_frame(swing(t)), pose_fn=pose, limbs_fn=limbs)
    assert body["status"] == "FAIL", body                                   # the A8 behaviour (reproduces the false FAIL)
    monkeypatch.setattr(avvisual, "MOTION_REGION", "limb")
    _, limb = _visual_case(tmp_path / "b", mieng_fn=lambda t: 0.0, render_fn=lambda t: _thin_frame(swing(t)), pose_fn=pose, limbs_fn=limbs)
    assert limb["status"] == "PASS", limb
    pairs = limb["scenes"][0]["characters"][0]["pairs"]
    assert any(p.get("limbs", {}).get("armR", 0) > p["body"] for p in pairs if "body" in p)
    _, frozen = _visual_case(tmp_path / "c", mieng_fn=lambda t: 0.0, render_fn=lambda t: _thin_frame(0.0), pose_fn=pose, limbs_fn=limbs)
    assert frozen["status"] == "FAIL", frozen
    _, panned = _visual_case(tmp_path / "d", mieng_fn=lambda t: 0.0, render_fn=lambda t: _thin_frame(0.0, pan=12 * t), pose_fn=pose, limbs_fn=limbs)
    assert panned["status"] == "FAIL", panned
    # a limb whose own channels do not move is not measured on its box (the leg of a waving character, say)
    assert avvisual.moving_limbs({"pose": {"batR": 0.0, "duiL": 0.0}, "limbs": limbs(0)}, {"pose": {"batR": 5.0, "duiL": 30.0}, "limbs": limbs(5)}) == {}


def test_motion_native_tail_has_regional_proof_and_rejects_frozen_pan(tmp_path, monkeypatch):
    """The same thin-appendage oracle applies to native tail pose channels.

    Body dilution must be reproduced, and frozen/panned pixels must still fail;
    no peak/mean/correlation threshold is reduced for the positive case.
    """
    swing = lambda t: 28 * math.sin(2 * math.pi * .45 * t)
    pose = lambda t: {"duoi": swing(t), "duoiCong": .3*swing(t)}
    limbs = lambda t: {"petTail": _thin_limbs(swing(t))["armR"]}
    monkeypatch.setattr(avvisual, "MOTION_REGION", "body")
    _, body = _visual_case(tmp_path / "body", mieng_fn=lambda t: 0.,
                           render_fn=lambda t: _thin_frame(swing(t)), pose_fn=pose, limbs_fn=limbs)
    assert body["status"] == "FAIL"
    monkeypatch.setattr(avvisual, "MOTION_REGION", "limb")
    _, moving = _visual_case(tmp_path / "moving", mieng_fn=lambda t: 0.,
                             render_fn=lambda t: _thin_frame(swing(t)), pose_fn=pose, limbs_fn=limbs)
    assert moving["status"] == "PASS", moving
    _, frozen_pan = _visual_case(tmp_path / "frozen-pan", mieng_fn=lambda t: 0.,
                                 render_fn=lambda t: _thin_frame(0., pan=12*t), pose_fn=pose, limbs_fn=limbs)
    assert frozen_pan["status"] == "FAIL", frozen_pan
    assert not avvisual.moving_limbs({"pose":{"duoi":0.,"mieng":0.},"limbs":limbs(0)},
                                    {"pose":{"duoi":0.,"mieng":1.},"limbs":limbs(1)})


def test_limb_change_uses_the_bodys_subpixel_camera_shift():
    """A9 calibration finding: on a frozen frame panned by a fractional number of analysis pixels, a small limb crop
    with sharp edges measured 4-8 grey levels at the best INTEGER shift (frozen_pan rigs passed). The camera shift is
    now refined to a quarter pixel on the body crop and applied to the limb crop: the frozen limb stays near the body's
    residual, while a limb that really moves against the still body is still measured."""
    rng = np.random.default_rng(7)
    still = np.kron(rng.integers(0, 2, size=(80, 60)) * 160.0 + 40.0, np.ones((4, 4)))     # sharp-edged 320x240 frame

    def pan(img, px):                                   # camera pan by px screen pixels (bilinear, like a resampled crop)
        return avvisual._frac_shift(np.roll(img, int(px), axis=1), 0, px - int(px))

    a, b = still, pan(still, 9.0)                       # 9 px = 4.5 analysis px at the body's factor 2
    body_a, body_b = a[40:280, 30:210], b[40:280, 30:210]
    limb_a, limb_b = a[100:160, 60:100], b[100:160, 60:100]
    _, shift = avvisual._pair_change(body_a, body_b)
    f = avvisual.body_factor(body_a.shape[0])
    assert f == 2 and shift[1] % 1 != 0, shift          # a fractional camera shift was found
    frozen_limb = avvisual._pair_change(limb_a, limb_b, f, shift)[0]
    integer_only = avvisual._pair_change(limb_a, limb_b, f, (round(shift[0]), round(shift[1])))[0]
    assert frozen_limb < 0.5 * integer_only, (frozen_limb, integer_only, shift)     # binary 160-level edges: worst case
    moved = b.copy()
    moved[110:150, 70:90] = 255.0                       # the arm moved: new content inside the limb box only
    assert avvisual._pair_change(limb_a, moved[100:160, 60:100], f, shift)[0] > 5 * frozen_limb


def test_unmeasurable_limb_crop_never_counts_as_motion():
    """A9 independent review (P1, fail-open): a limb crop narrower than the body's camera shift has no overlap at that
    shift; the measurement returned inf and max(body, inf) made a frozen film PASS. A limb crop too small for the
    body's downscale crashed (P2). Both are "not measured" now: the pair keeps the body value."""
    a = np.random.default_rng(3).uniform(0, 255, size=(40, 12))
    assert math.isnan(avvisual._pair_change(a, a, 2, (0.0, 4.0))[0])           # identical crops, shift beyond the crop
    assert math.isnan(avvisual._pair_change(a[:1, :5], a[:1, :5], 2, (0.0, 0.0))[0])   # smaller than the factor
    assert avvisual._pair_change(a, a, 2, (0.0, 0.0))[0] == 0.0                 # measurable: unchanged behaviour


# ------------------------------------------------------------------------------------------ report / publication
def test_report_is_unverified_without_probe_and_never_published(gen, monkeypatch):
    from aethercartoon import probe

    def no_chrome(*a, **k):
        raise probe.ProbeError("no Chrome/Chromium found (set CHROME): the DOM probe cannot run")
    monkeypatch.setattr(probe, "probe_composition", no_chrome)
    rep = V.verify_film(gen, sheet=False, write=False)
    assert rep["status"] == "UNVERIFIED" and rep["pass"] is False, V.summary(rep)
    for k in ("decode", "frames", "duration", "timeline", "dialogue", "audio_mix", "subtitles"):
        assert rep["checks"][k]["status"] == "PASS", (k, rep["checks"][k])
    assert rep["checks"]["mouth"]["status"] == "UNVERIFIED" and rep["checks"]["continuity"]["status"] == "UNVERIFIED"
    assert V.status_of(rep) == "UNVERIFIED" and V.status_of({"pass": True}) == "PASS" and V.status_of({"pass": False}) == "FAIL"


def test_perf_instrumentation_does_not_change_the_report(gen, monkeypatch):
    """A7: sub-stage timing is observational only."""
    from aethercartoon import probe
    from aethercartoon.perf import Perf

    monkeypatch.setattr(probe, "probe_composition", lambda *a, **k: (_ for _ in ()).throw(probe.ProbeError("skip")))
    plain = V.verify_film(gen, sheet=False, write=False)
    p = Perf()
    timed = V.verify_film(gen, sheet=False, write=False, perf=p)
    assert json.dumps(plain, sort_keys=True) == json.dumps(timed, sort_keys=True)
    stages = sorted(e["stage"] for e in p.events)      # decode/probes run in worker threads (A7 speed): order varies
    n = len(plain["checks"]["duration"]["scenes"])
    assert stages == sorted(["verify.decode_video", "verify.decode_audio", "verify.audio_decode", "verify.audio", "verify.cues",
                             "verify.dom_probe_wait", "verify.visual"] + ["verify.dom_probe"] * n)
    dec = next(e for e in p.events if e["stage"] == "verify.decode_video")
    assert dec["frames"] == plain["checks"]["decode"]["frames"] and dec["thread"].startswith("verify")


def test_truncated_film_fails_frames_and_duration(gen, tmp_path, monkeypatch):
    from aethercartoon import probe
    monkeypatch.setattr(probe, "probe_composition", lambda *a, **k: (_ for _ in ()).throw(probe.ProbeError("skip")))
    d = _mut(gen, tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d / "film.mp4"), "-t", "5.0", "-c", "copy", str(d / "t.mp4")], check=True)
    (d / "t.mp4").replace(d / "film.mp4")
    rep = V.verify_film(d, sheet=False, write=False)
    assert rep["status"] == "FAIL" and rep["checks"]["frames"]["status"] == "FAIL" and rep["checks"]["duration"]["status"] == "FAIL"


def test_verify_cli_exit_code_follows_the_report(gen, tmp_path, monkeypatch, capsys):
    """A9 mutation finding (operator false_success_cli survived the unit suite): `aether verify` must exit non-zero
    (2) when the film fails, so scripts and batch jobs cannot mistake a failed film for a good one."""
    from aethercartoon import cli, probe
    monkeypatch.setattr(probe, "probe_composition", lambda *a, **k: (_ for _ in ()).throw(probe.ProbeError("skip")))
    d = _mut(gen, tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d / "film.mp4"), "-t", "5.0", "-c", "copy", str(d / "t.mp4")], check=True)
    (d / "t.mp4").replace(d / "film.mp4")
    assert cli.main(["verify", str(d)]) == 2
    out = capsys.readouterr().out
    assert "FAIL" in out and "frames" in out


def test_written_verify_report_carries_no_local_paths(gen, tmp_path, monkeypatch):
    """A10 / SEC-3: verify.json recorded the film's absolute path (incl. the OS user name, and a stale .candidates
    path once published). Written reports are portable: paths inside the generation are relative."""
    import os
    from aethercartoon import probe
    monkeypatch.setattr(probe, "probe_composition", lambda *a, **k: (_ for _ in ()).throw(probe.ProbeError("skip")))
    d = _mut(gen, tmp_path)
    rep = V.verify_film(d, sheet=False, write=True)
    text = (d / "verify.json").read_text(encoding="utf-8")
    for local in {str(d), str(Path.home()), str(Path(__file__).resolve().parents[1])}:
        assert local not in text and local.replace("\\", "\\\\") not in text, local
    assert json.loads(text)["film"] == "film.mp4" and Path(rep["film"]).is_absolute()     # in memory: unchanged


def test_unreadable_manifest_is_a_clear_error(gen, tmp_path):
    d = _mut(gen, tmp_path)
    (d / "manifest.json").write_text('{"schema": 3, "output": ', encoding="utf-8")
    with pytest.raises(AetherError, match="unreadable"):
        V.verify_film(d, sheet=False, write=False)


def test_normalize_keeps_last_frame_of_silent_scene(tmp_path):
    """NEW-A4-03: 53 frames at 24 fps = 2.208333 s; a millisecond-rounded silence cut the 53rd frame."""
    raw = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24", "-frames:v", "53",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(raw)], check=True)
    from aethercartoon.util import ffprobe

    out = tmp_path / "part.mp4"
    subprocess.run([str(c) for c in pipeline.normalize_cmd(raw, ffprobe(raw), 320, 180, 24, out)], check=True)
    n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
                        "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    assert int(n) == 53


def test_normalize_keeps_audio_in_sync_with_video(tmp_path):
    """A9 mutation finding (operator timestamp_audio_shift survived the unit suite): a scene part's audio must stay
    where it was against its video. A 10 ms click at exactly 1.000 s in the raw render must be at 1.000 s in the part."""
    raw = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30", "-f", "lavfi", "-i",
                    "aevalsrc='if(between(t,1,1.01),0.8*sin(2*PI*1000*t),0)':s=48000:c=stereo:d=3",
                    "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(raw)], check=True)
    from aethercartoon.util import ffprobe

    out = tmp_path / "part.mp4"
    subprocess.run([str(c) for c in pipeline.normalize_cmd(raw, ffprobe(raw), 320, 180, 30, out)], check=True)
    pcm = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-ar", "48000", "-"],
                                       capture_output=True, check=True).stdout, np.int16).astype(float)
    onset = int(np.argmax(np.abs(pcm) > 0.3 * np.abs(pcm).max())) / 48000
    assert abs(onset - 1.0) < 0.005, onset


@pytest.mark.parametrize("frames,fps", [(276, 30), (53, 24), (864, 30), (1, 30)])
def test_silent_part_audio_is_exactly_as_long_as_its_video(tmp_path, frames, fps):
    """NEW-A7-01: '-shortest' cut the added silence at an AAC packet boundary (9.2 s scene -> 9.194667 s of audio), so
    every scene after a dialogue-free scene played 5.33 ms early (cumulative; audio_mix FAIL on longform-5min)."""
    raw = tmp_path / "raw.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={fps}", "-frames:v", str(frames),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(raw)], check=True)
    from aethercartoon.util import ffprobe

    out = tmp_path / "part.mp4"
    subprocess.run([str(c) for c in pipeline.normalize_cmd(raw, ffprobe(raw), 320, 180, fps, out)], check=True)
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-ar", "48000", "-"],
                         capture_output=True, check=True).stdout
    n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
                        "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    assert int(n) == frames
    from aethercartoon import doctor

    exact, got = frames * 48000 // fps, len(pcm) // 2
    ver = doctor.parse_version(subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0])
    if ver is not None and ver >= (9, 1):                               # production minimum (doctor): exact, no packet rounding
        assert got == exact, (got, exact)
    else:                                                               # older decoders keep AAC end padding (whole frames);
        assert exact <= got < exact + 1024, (got, exact, ver)           # the defect made the audio SHORTER than the video
