"""A8 / NEW-A8-02: per-action sound effects — screenplay validation, asset snapshot, binding, schedule and audio checks.

The schedule and audio oracles are exercised on synthetic data with known answers; real films (scripts/bench
fixture longform-a8-1min and its negative controls) are covered by docs/campaign-a/evidence/A4-calibrate.py and the
A8 evidence."""
import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from aethercartoon import assets, avaudio, avsfx, expect
from aethercartoon.config import AetherError, Settings
from aethercartoon.schema import SchemaError
from aethercartoon.screenplay import load

ROOT = Path(__file__).resolve().parents[1]
HELLO = json.loads((ROOT / "examples" / "films" / "hello.screenplay.json").read_text(encoding="utf-8"))


def _wav(path: Path, seconds=0.3, sr=24000, freq=900.0, seed=0) -> Path:
    t = np.arange(int(seconds * sr)) / sr
    rng = np.random.default_rng(seed)
    x = 0.4 * np.sin(2 * np.pi * freq * t) * np.exp(-t * 6) + 0.05 * rng.standard_normal(t.size)
    sf.write(str(path), x.astype("float32"), sr, subtype="PCM_16")
    return path


def _screenplay(tmp_path: Path, sounds) -> Path:
    d = copy.deepcopy(HELLO)
    d["scenes"][0]["sounds"] = sounds
    p = tmp_path / "x.screenplay.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


# ------------------------------------------------------------------------------------------------ screenplay
def test_sounds_are_accepted_and_normalised(tmp_path):
    who = HELLO["scenes"][0]["characters"][0]
    who = who if isinstance(who, str) else who["name"]
    plan = load(_screenplay(tmp_path, {"wave": "a.wav", f"{who}.nod": {"file": "b.wav", "volume": 0.5, "at": 0.1}}), Settings())
    sc = plan.scenes[0]
    assert sc.sounds == {"wave": {"file": "a.wav", "volume": 1.0, "at": 0.0}, f"{who}.nod": {"file": "b.wav", "volume": 0.5, "at": 0.1}}
    assert sc.upstream["sounds"] == sc.sounds


@pytest.mark.parametrize("sounds,match", [
    ({}, "must not be empty"),
    ({"bad key": "a.wav"}, "action name"),
    ({"nobody.wave": "a.wav"}, "not in this scene's characters"),
    ({"wave": {"file": "a.wav", "volume": 0}}, "volume"),
    ({"wave": {"file": "a.wav", "volume": 1.5}}, "volume"),
    ({"wave": {"file": "a.wav", "at": -0.1}}, "at"),
    ({"wave": {"file": "a.wav", "loop": True}}, "loop"),
    ({"wave": {"volume": 0.5}}, "file"),
    ({"wave": ""}, "file"),
    ([["wave", "a.wav"]], "sounds"),
])
def test_bad_sound_tables_are_rejected(tmp_path, sounds, match):
    with pytest.raises((AetherError, SchemaError), match=match):
        load(_screenplay(tmp_path, sounds), Settings())


# ------------------------------------------------------------------------------------------------ assets
def test_sound_snapshot_is_content_addressed_and_shared_files_record_every_field(tmp_path):
    _wav(tmp_path / "a.wav")
    scene = {"sounds": {"wave": {"file": "a.wav", "volume": 1.0, "at": 0.0}, "nod": {"file": "./a.wav", "volume": 0.5, "at": 0.0}}}
    snap = assets.snapshot(scene, 0, tmp_path, [tmp_path])
    assert len(snap) == 1 and snap[0].fields == ["scenes[0].sounds.wave.file", "scenes[0].sounds.nod.file"]
    assert scene["sounds"]["wave"]["file"] == scene["sounds"]["nod"]["file"] == snap[0].name
    assert snap[0].name.startswith(f"assets/{snap[0].sha256[:16]}-") and snap[0].name.endswith(".wav")


@pytest.mark.parametrize("make,match", [
    (lambda d: (d / "a.mp3").write_bytes(b"ID3"), "unsupported type"),
    (lambda d: (d / "a.wav").write_bytes(b"not a wav at all"), "not a readable WAV"),
    (lambda d: _wav(d / "a.wav", seconds=31, sr=8000), "longer than"),
])
def test_bad_sound_files_are_rejected(tmp_path, make, match):
    make(tmp_path)
    name = "a.mp3" if (tmp_path / "a.mp3").exists() else "a.wav"
    with pytest.raises(AetherError, match=match):
        assets.snapshot({"sounds": {"wave": {"file": name, "volume": 1.0, "at": 0.0}}}, 0, tmp_path, [tmp_path])


def test_sound_outside_the_asset_roots_is_rejected(tmp_path):
    root, other = tmp_path / "root", tmp_path / "other"
    root.mkdir(), other.mkdir()
    _wav(other / "a.wav")
    with pytest.raises(AetherError, match="outside the allowed asset roots"):
        assets.snapshot({"sounds": {"wave": {"file": str(other / "a.wav"), "volume": 1.0, "at": 0.0}}}, 0, root, [root])


# ------------------------------------------------------------------------------------------------ binding
def _bind(tmp_path, tags, declared):
    problems = []
    sp = SimpleNamespace(id="s", index=0)
    return expect._sfx_clips(sp, tmp_path, tags, declared, 10.0, 0.0, problems), problems


def test_binding_accepts_declared_bytes_and_volume_and_rejects_the_rest(tmp_path):
    w = _wav(tmp_path / "x.wav")
    other = _wav(tmp_path / "y.wav", freq=300, seed=1)
    sha = expect.sha256_file(w)
    declared = {"wave": {"file": "a.wav", "volume": 0.5, "at": 0.0, "sha256": sha}}
    tag = lambda src, vol="0.5", dur="0.30": {"id": "sound-1", "src": src, "data-start": "1.00", "data-duration": dur, "data-volume": vol}
    clips, problems = _bind(tmp_path, [tag("x.wav")], declared)
    assert not problems and clips[0].keys == ["wave"] and clips[0].gain == 0.5
    assert "not the file of any declared sound" in _bind(tmp_path, [tag(other.name)], declared)[1][0]
    assert "is not the declared volume" in _bind(tmp_path, [tag("x.wav", vol="1")], declared)[1][0]
    assert "WAV length" in _bind(tmp_path, [tag("x.wav", dur="0.90")], declared)[1][0]
    assert "not in the generation" in _bind(tmp_path, [tag("gone.wav")], declared)[1][0]


# ------------------------------------------------------------------------------------------------ schedule
def _sched_case(clips, steps, sounds=None):
    sounds = sounds or {"wave": {"volume": 1.0, "at": 0.0, "sha256": "A"}, "bella.bark": {"volume": 0.8, "at": 0.1, "sha256": "B"}}
    sfx = [SimpleNamespace(clip_id=f"sound-{i}", clip_src=f"{c[0]}.wav", sha256=c[0], volume=c[1], clip_start=c[2]) for i, c in enumerate(clips)]
    exp = SimpleNamespace(scenes=[SimpleNamespace(id="s", sounds=sounds, sfx=sfx)])
    seqs = {}
    for who, name, start, *off in steps:
        seqs.setdefault(who, []).append({"name": name, "start": start, "off": bool(off and off[0])})
    probe = {"sequences": [{"host": who, "steps": st} for who, st in seqs.items()]}
    return avsfx.check_schedule(exp, {"s": probe}, {})[0]


def test_schedule_matches_action_steps_one_to_one():
    ok = _sched_case([("A", 1.0, 1.00), ("A", 1.0, 3.50), ("B", 0.8, 2.10)],
                     [("mia", "wave", 1.0), ("bella", "bark", 2.0), ("mia", "wave", 3.5), ("mia", "speakCues", 0.5)])
    assert ok["status"] == "PASS" and ok["matched"] == 3, ok


@pytest.mark.parametrize("clips,steps,needle", [
    ([("A", 1.0, 1.00)], [("mia", "wave", 1.0), ("mia", "wave", 3.5)], "no 'wave' sound clip"),            # missing
    ([("A", 1.0, 1.00), ("A", 1.0, 2.00)], [("mia", "wave", 1.0)], "no action step"),                      # extra
    ([("A", 1.0, 1.30)], [("mia", "wave", 1.0)], "no 'wave' sound clip"),                                  # shifted 0.3 s
    ([("A", 0.5, 1.00)], [("mia", "wave", 1.0)], "no 'wave' sound clip"),                                  # wrong volume
    ([("B", 0.8, 1.00)], [("mia", "wave", 1.0)], "no 'wave' sound clip"),                                  # wrong file
    ([("B", 0.8, 2.00)], [("bella", "bark", 2.0)], "no 'bella.bark' sound clip"),                          # "at" ignored
    ([("A", 1.0, 1.00)], [("rosa", "bark", 1.0), ("mia", "wave", 1.0)], None),                              # bark: only bella's
    ([("A", 1.0, 1.00)], [("mia", "wave", 1.0), ("mia", "wave", 2.0, True)], None),                        # off step: no sound
])
def test_schedule_counterexamples(clips, steps, needle):
    res = _sched_case(clips, steps)
    if needle is None:
        assert res["status"] == "PASS", res
    else:
        assert res["status"] == "FAIL" and any(needle in p for p in res["problems"]), res


def test_who_action_key_wins_over_action_key():
    sounds = {"bark": {"volume": 1.0, "at": 0.0, "sha256": "A"}, "bella.bark": {"volume": 0.5, "at": 0.0, "sha256": "B"}}
    assert _sched_case([("B", 0.5, 2.0), ("A", 1.0, 3.0)], [("bella", "bark", 2.0), ("max", "bark", 3.0)], sounds)["status"] == "PASS"
    assert _sched_case([("A", 1.0, 2.0)], [("bella", "bark", 2.0)], sounds)["status"] == "FAIL"


def test_probe_failure_leaves_the_schedule_unverified():
    exp = SimpleNamespace(scenes=[SimpleNamespace(id="s", sounds={"wave": {}}, sfx=[])])
    assert avsfx.check_schedule(exp, {}, {"s": "browser crashed"})[0]["status"] == "UNVERIFIED"


# ------------------------------------------------------------------------------------------------ audio
SR = avaudio.SR


def _audio_case(tmp_path, film_fn, volume=0.5, start=2.0):
    clip = sf.read(str(_wav(tmp_path / "s.wav", seconds=0.4, sr=SR, freq=700)), dtype="float64")[0]
    other = sf.read(str(_wav(tmp_path / "o.wav", seconds=0.4, sr=SR, freq=1500, seed=3)), dtype="float64")[0]
    x = SimpleNamespace(scene="s", clip_id="sound-1", clip_src="s.wav", clip_start=start, keys=["wave"], start=start,
                        volume=volume, gain=volume)
    sc = SimpleNamespace(id="s", lines=[], sfx=[x], frames=5 * 30, offset_frames=0)
    exp = SimpleNamespace(duration=5.0, fps=30, blend_frames=0, scenes=[sc], sfx=[x])
    film = np.zeros(5 * SR)
    film_fn(film, clip, other)
    film += 1e-4 * np.random.default_rng(9).standard_normal(film.size)          # codec-like noise floor
    return avaudio.check_sfx(exp, film, {"s.wav": clip}, gain=0.8)[0]


def _put(film, clip, at, scale):
    i = int(round(at * SR))
    film[i:i + clip.size] += scale * clip


@pytest.mark.parametrize("fn,ok", [
    (lambda f, c, o: _put(f, c, 2.0, 0.8 * 0.5), True),              # present at the film gain x volume
    (lambda f, c, o: None, False),                                   # dropped
    (lambda f, c, o: _put(f, c, 2.15, 0.8 * 0.5), False),            # 150 ms late
    (lambda f, c, o: _put(f, c, 2.0, 0.8 * 0.1), False),             # far too quiet (-14 dB)
    (lambda f, c, o: _put(f, o, 2.0, 0.8 * 0.5), False),             # another recording
])
def test_sfx_audio_counterexamples(tmp_path, fn, ok):
    res = _audio_case(tmp_path, fn)
    assert (res["status"] == "PASS") is ok, res


def test_expected_mix_weights_sound_effects_by_volume_and_lines_unchanged(tmp_path):
    clip = np.linspace(-0.5, 0.5, 1000)
    ln = SimpleNamespace(clip_src="l", clip_start=0.1, gain=1.0)
    x = SimpleNamespace(clip_src="x", clip_start=0.5, gain=0.25)
    sc = SimpleNamespace(lines=[ln], sfx=[x], frames=30, offset_frames=0)
    exp = SimpleNamespace(duration=1.0, fps=30, blend_frames=0, scenes=[sc])
    full = avaudio.expected_track(exp, {"l": clip, "x": clip})
    a, b = int(0.5 * SR), int(0.5 * SR) + 1000
    assert np.allclose(full[a:b], 0.25 * clip)
    assert np.array_equal(avaudio.expected_segment(exp, {"l": clip, "x": clip}, 0, full.size), full)
    assert not np.any(avaudio.expected_segment(exp, {"l": clip, "x": clip}, a, b, skip=x))


def test_verdict_is_not_applicable_without_sounds():
    exp = SimpleNamespace(sounds_declared=False, sfx=[], sfx_problems=[])
    assert avsfx.verdict(exp, None, [])["status"] == "NOT_APPLICABLE"
    bad = SimpleNamespace(sounds_declared=True, sfx=[], sfx_problems=["scene s sound-1: x.wav is not the file of any declared sound"])
    assert avsfx.verdict(bad, None, [])["status"] == "FAIL"
