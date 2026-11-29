"""A5: lip-sync backend selection, Rhubarb identity / provisioning, manifest + cache keys, and the verifier's backend check.

Dependency-light: no Rhubarb, no models, no renderer. The real Rhubarb runs are in tests/test_integration.py (E2E).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from aethercartoon import avaudio, expect, lipsync, screenplay
from aethercartoon import verify as V
from aethercartoon.config import AetherError, Settings, load_lock
from aethercartoon.pipeline import STAGE_VERSION, Producer

ROOT = Path(__file__).resolve().parent.parent
HELLO = ROOT / "examples" / "films" / "hello.screenplay.json"


def _ident(pinned=True, digest="d" * 64, version="1.14.0", problem=None, exe=None):
    return {"origin": "installed", "exe_name": "rhubarb", "version": version, "runtime_sha256": digest, "platform": "linux-x64",
            "pinned": pinned, "problem": None if pinned else (problem or "differs from the pinned build"), "_exe": exe or Path("/x/rhubarb")}


# --------------------------------------------------------------------------------------------- selection
def test_backends_match_the_screenplay_schema():
    assert lipsync.BACKENDS == screenplay.LIPSYNC_BACKENDS == ("auto", "rhubarb", "spectral", "amplitude")


@pytest.mark.parametrize("forced", ["spectral", "amplitude"])
def test_forced_dependency_free_backends_never_use_rhubarb(forced):
    sel = lipsync.select(forced, _ident())
    assert sel.selected == forced and not sel.phoneme and sel.fallback is None
    assert sel.key() == {"backend": forced, "rhubarb": None}       # installing/updating Rhubarb does not invalidate these
    assert "RHUBARB" not in sel.env({"RHUBARB": "/somewhere/rhubarb", "PATH": "p"})


def test_auto_uses_pinned_rhubarb_and_keys_its_runtime():
    sel = lipsync.select("auto", _ident(digest="a" * 64, exe=Path("/opt/rh/rhubarb")))
    assert sel.selected == "rhubarb" and sel.phoneme and sel.fallback is None
    assert sel.key() == {"backend": "rhubarb", "rhubarb": "a" * 64}
    assert sel.env({"PATH": "p"})["RHUBARB"] == str(Path("/opt/rh/rhubarb"))
    rec = sel.record()
    assert rec["phoneme_based"] is True and rec["rhubarb"]["version"] == "1.14.0" and "_exe" not in rec["rhubarb"]
    json.dumps(rec)                                                  # manifest-serialisable, no machine path


@pytest.mark.parametrize("ident,reason", [(None, "not installed"), (_ident(pinned=False, problem="Rhubarb 1.13.0 is not the pinned 1.14.0"), "1.13.0")])
def test_auto_falls_back_to_spectral_with_a_recorded_reason(ident, reason):
    sel = lipsync.select("auto", ident)
    assert sel.selected == "spectral" and not sel.phoneme and reason in sel.fallback
    rec = sel.record()
    assert rec["requested"] == "auto" and rec["selected"] == "spectral" and rec["phoneme_based"] is False and rec["fallback"]
    assert "RHUBARB" not in sel.env({"RHUBARB": "/elsewhere/rhubarb"})      # upstream can never pick it up behind our back


def test_rhubarb_requested_but_missing_fails_clearly():
    with pytest.raises(AetherError, match=r"not installed.*Nothing was produced.*install-rhubarb"):
        lipsync.select("rhubarb", None)


def test_rhubarb_unpinned_fails_in_strict_and_is_flagged_in_dev(tmp_path):
    exe = tmp_path / "rhubarb"
    exe.write_bytes(b"x")
    with pytest.raises(AetherError, match=r"strict.*differs from the pinned build.*--dev"):
        lipsync.select("rhubarb", _ident(pinned=False, exe=exe), "strict")
    sel = lipsync.select("rhubarb", _ident(pinned=False, exe=exe), "dev")
    assert sel.selected == "rhubarb" and sel.dev_problem and sel.record()["dev_problem"]
    with pytest.raises(AetherError, match="strict"):
        lipsync.select("rhubarb", _ident(pinned=False, version=None, exe=exe), "dev")      # a binary that does not run: never


def test_unknown_backend_is_rejected():
    with pytest.raises(AetherError, match="unknown backend"):
        lipsync.select("phonemes", None)


def test_backend_changes_the_compile_cache_key():
    keys = {json.dumps(lipsync.select(b, _ident(digest=d)).key(), sort_keys=True)
            for b, d in (("spectral", "a" * 64), ("amplitude", "a" * 64), ("rhubarb", "a" * 64), ("rhubarb", "b" * 64))}
    assert len(keys) == 4
    assert lipsync.select("spectral", _ident(digest="a" * 64)).key() == lipsync.select("spectral", None).key()
    assert STAGE_VERSION["compile"] >= 4                             # compile now passes the resolved --cues explicitly


# --------------------------------------------------------------------------------------------- screenplay / CLI
def _load(tmp_path, output: dict, overrides=None):
    sp = json.loads(HELLO.read_text(encoding="utf-8"))
    sp["output"] = {**sp.get("output", {}), **output}
    p = tmp_path / "x.screenplay.json"
    p.write_text(json.dumps(sp), encoding="utf-8")
    return screenplay.load(p, Settings(), overrides)


def test_screenplay_lipsync_default_field_and_override(tmp_path):
    assert screenplay.load(HELLO, Settings()).lipsync == "auto"                    # v0.1 screenplays keep working
    assert _load(tmp_path, {"lipsync": "amplitude"}).lipsync == "amplitude"
    plan = _load(tmp_path, {"lipsync": "amplitude"}, {"lipsync": "rhubarb"})
    assert plan.lipsync == "rhubarb" and plan.overrides == {"lipsync": "rhubarb"}  # recorded so verification re-derives it


@pytest.mark.parametrize("bad", ["phoneme", "", 3, None, ["rhubarb"]])
def test_screenplay_lipsync_invalid_values(tmp_path, bad):
    with pytest.raises(AetherError, match="output.lipsync"):
        _load(tmp_path, {"lipsync": bad})


def test_cli_exposes_lipsync_choices():
    from aethercartoon.cli import build_parser

    a = build_parser().parse_args(["produce", str(HELLO), "--lipsync", "spectral"])
    assert a.lipsync == "spectral"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["produce", str(HELLO), "--lipsync", "magic"])
    assert build_parser().parse_args(["install-rhubarb", "--from-zip", "f.zip"]).from_zip == "f.zip"


# --------------------------------------------------------------------------------------------- identity / provisioning
def _fake_runtime(d: Path, name="rhubarb") -> Path:
    (d / "res" / "sphinx").mkdir(parents=True)
    (d / name).write_bytes(b"\x7fELF fake rhubarb")
    (d / "res" / "sphinx" / "model.bin").write_bytes(b"acoustic model")
    return d / name


def test_runtime_digest_covers_executable_and_models_and_is_location_independent(tmp_path):
    a, b = _fake_runtime(tmp_path / "a"), _fake_runtime(tmp_path / "deep" / "b")
    assert lipsync.runtime_digest(a) == lipsync.runtime_digest(b)
    (tmp_path / "a" / "res" / "sphinx" / "model.bin").write_bytes(b"other acoustic model")
    assert lipsync.runtime_digest(a) != lipsync.runtime_digest(b)
    c = _fake_runtime(tmp_path / "c")
    c.write_bytes(b"\x7fELF patched")
    assert lipsync.runtime_digest(c) != lipsync.runtime_digest(b)


def _settings_with_pin(tmp_path, tag, runtime, zip_bytes=b"", root="Rhubarb-Lip-Sync-1.14.0-Test", bytes_=None):
    lock = load_lock()
    lock["rhubarb"] = {**lock["rhubarb"], "platforms": {tag: {
        "url": "https://invalid.example/rh.zip", "bytes": len(zip_bytes) if bytes_ is None else bytes_,
        "zip_sha256": hashlib.sha256(zip_bytes).hexdigest(), "archive_root": root, "runtime_sha256": runtime}}}
    return Settings(lock=lock)


def test_identify_order_and_pin_comparison(tmp_path, monkeypatch):
    tag = "linux-x64"
    exe = _fake_runtime(tmp_path / "rt")
    monkeypatch.setattr(lipsync, "platform_tag", lambda: tag)
    monkeypatch.setattr(lipsync, "_version", lambda e: "1.14.0")
    monkeypatch.setenv("RHUBARB", str(exe))
    s = _settings_with_pin(tmp_path, tag, lipsync.runtime_digest(exe))
    ident = lipsync.identify(s)
    assert ident["origin"] == "RHUBARB" and ident["pinned"] and ident["problem"] is None
    monkeypatch.setattr(lipsync, "_version", lambda e: "1.13.0")
    assert "not the pinned 1.14.0" in lipsync.identify(s)["problem"]
    monkeypatch.setattr(lipsync, "_version", lambda e: "1.14.0")
    s2 = _settings_with_pin(tmp_path, tag, "0" * 64)
    assert not lipsync.identify(s2)["pinned"] and "differs" in lipsync.identify(s2)["problem"]
    monkeypatch.setenv("RHUBARB", str(tmp_path / "missing"))
    assert "missing file" in lipsync.identify(s)["problem"]
    monkeypatch.delenv("RHUBARB")
    monkeypatch.setenv("AETHER_RHUBARB_DIR", str(tmp_path / "empty"))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing-here"))
    assert lipsync.identify(s) is None


def _zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def _archive(root="Rhubarb-Lip-Sync-1.14.0-Test", exe="rhubarb", extra=None):
    return _zip({f"{root}/{exe}": b"\x7fELF fake rhubarb", f"{root}/res/sphinx/model.bin": b"acoustic model",
                 f"{root}/LICENSE.md": b"MIT", f"{root}/extras/plugin.jsx": b"not needed", f"{root}/tests/x.wav": b"not needed",
                 **(extra or {})})


def test_install_from_zip_verifies_before_and_after_extracting(tmp_path, monkeypatch):
    tag = "linux-x64"
    monkeypatch.setenv("AETHER_RHUBARB_DIR", str(tmp_path / "tools"))
    ref = _fake_runtime(tmp_path / "ref")
    data = _archive(extra={"Rhubarb-Lip-Sync-1.14.0-Test/../escaped.txt": b"x", "../escaped2.txt": b"x"})
    (tmp_path / "rh.zip").write_bytes(data)
    s = _settings_with_pin(tmp_path, tag, lipsync.runtime_digest(ref), data)
    exe = lipsync.install(s, tmp_path / "rh.zip", tag=tag, log=lambda m: None)
    assert exe.is_file() and lipsync.runtime_digest(exe) == lipsync.runtime_digest(ref)
    kept = sorted(p.relative_to(exe.parent).as_posix() for p in exe.parent.rglob("*") if p.is_file())
    assert kept == ["LICENSE.md", "res/sphinx/model.bin", "rhubarb"]                  # no extras/tests, no traversal
    assert not list(tmp_path.rglob("escaped*.txt"))
    if os.name == "posix":
        assert os.access(exe, os.X_OK)
    msgs = []
    lipsync.install(s, tmp_path / "rh.zip", tag=tag, log=msgs.append)
    assert "already installed" in msgs[0]
    assert not [p for p in (tmp_path / "tools").iterdir() if p.name.startswith(".")]   # no temporary leftovers


def test_install_rejects_a_wrong_archive_and_installs_nothing(tmp_path, monkeypatch):
    tag = "linux-x64"
    monkeypatch.setenv("AETHER_RHUBARB_DIR", str(tmp_path / "tools"))
    good = _archive()
    s = _settings_with_pin(tmp_path, tag, "0" * 64, good)
    (tmp_path / "evil.zip").write_bytes(_archive(extra={"Rhubarb-Lip-Sync-1.14.0-Test/res/extra": b"tampered"}))
    with pytest.raises(AetherError, match="archive digest mismatch.*Nothing was installed"):
        lipsync.install(s, tmp_path / "evil.zip", tag=tag, log=lambda m: None)
    (tmp_path / "good.zip").write_bytes(good)
    with pytest.raises(AetherError, match="runtime digest.*Nothing was installed"):              # archive ok, runtime pin wrong
        lipsync.install(s, tmp_path / "good.zip", tag=tag, log=lambda m: None)
    assert not (tmp_path / "tools").exists() or not any(p.is_file() for p in (tmp_path / "tools").rglob("*"))


def test_install_never_downloads_in_offline_mode_and_rejects_unsupported_platforms(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHER_RHUBARB_DIR", str(tmp_path / "tools"))
    s = _settings_with_pin(tmp_path, "linux-x64", "0" * 64, b"z")
    s.offline = True
    monkeypatch.setattr(lipsync, "_download", lambda *a: pytest.fail("must not download"))
    with pytest.raises(AetherError, match="offline"):
        lipsync.install(s, None, tag="linux-x64", log=lambda m: None)
    with pytest.raises(AetherError, match="unsupported here"):
        lipsync.install(s, None, tag="macos-arm64", log=lambda m: None)


def test_lock_pins_both_declared_platforms():
    rh = load_lock()["rhubarb"]
    assert rh["version"] == "1.14.0" and set(rh["platforms"]) == {"windows-x64", "linux-x64"}
    for tag, pin in rh["platforms"].items():
        assert pin["url"].startswith("https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/")
        assert len(pin["zip_sha256"]) == len(pin["runtime_sha256"]) == 64 and pin["bytes"] > 1e7
        assert pin["archive_root"] in pin["url"]
    assert "trust-on-first-use" in rh["pin_basis"]


# --------------------------------------------------------------------------------------------- compile + verifier
def _cue_file(d: Path, name: str, method: str) -> None:
    cue = {"metadata": {"soundFile": "x.wav", "duration": 1.0, "method": method}, "mouthCues": [{"start": 0, "end": 1.0, "value": "X"}]}
    (d / name).write_text(f"window.VOICE_CUES = {{}};\nwindow.VOICE_CUES['k'] = {json.dumps(cue)};\n", encoding="utf-8")


def test_compile_rejects_cue_files_from_another_backend(tmp_path):
    _cue_file(tmp_path, "a_1.cues.js", "spectral")
    _cue_file(tmp_path, "b_2.cues.js", "spectral")
    me = SimpleNamespace(lipsync=lipsync.select("spectral", None))
    Producer._check_cue_backend(me, tmp_path, "s")
    me = SimpleNamespace(lipsync=lipsync.select("auto", _ident()))
    with pytest.raises(AetherError, match="made by 'spectral', not the selected backend 'rhubarb'"):
        Producer._check_cue_backend(me, tmp_path, "s")


@pytest.fixture(scope="module")
def gen4(tmp_path_factory):
    """The A4 synthetic generation promoted to manifest schema 4 with a spectral lipsync record."""
    from test_av_acceptance import TWO, make_gen

    g = make_gen(tmp_path_factory.mktemp("syn4"), TWO, transition=("fade", 0.5))
    for f in g.rglob("*.cues.js"):
        f.write_text(f.read_text(encoding="utf-8").replace('"method": "synthetic"', '"method": "spectral"'), encoding="utf-8")
    mf = json.loads((g / "manifest.json").read_text(encoding="utf-8"))
    mf["schema"] = 4
    mf["lipsync"] = lipsync.select("auto", None).record()
    (g / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")
    return g


def _cues_check(d: Path, edit_manifest=None, edit_cues=None):
    if edit_manifest:
        mf = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        edit_manifest(mf)
        (d / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")
    if edit_cues:
        p = sorted((d / "scenes/a").glob("mia_*.cues.js"))[0]
        p.write_text(edit_cues(p.read_text(encoding="utf-8")), encoding="utf-8")
    exp = expect.build(d, json.loads((d / "manifest.json").read_text(encoding="utf-8")))
    clips = {ln.clip_src: avaudio.decode(ln.wav) for ln in exp.lines if ln.wav}
    return V._check_cues(exp, clips)


def _copy(gen, tmp_path):
    d = tmp_path / "m"
    shutil.copytree(gen, d)
    return d


def test_backend_record_and_labels_pass(gen4, tmp_path):
    res = _cues_check(_copy(gen4, tmp_path))
    assert res["status"] == "PASS", res
    assert res["backend"] == {"recorded": True, "requested": "auto", "selected": "spectral", "phoneme_based": False,
                              "fallback": "Rhubarb is not installed", "rhubarb_version": None, "rhubarb_pinned": None}


def _rh_record(mf):
    mf["lipsync"] = lipsync.select("rhubarb", _ident()).record()


@pytest.mark.parametrize("edit_manifest,edit_cues,needle", [
    (None, lambda t: t.replace('"method": "spectral"', '"method": "rhubarb"'), "labelled 'rhubarb'"),      # relabelled cue file
    (_rh_record, None, "was requested; the screenplay"),                                                   # manifest claims a request
    (lambda m: m["lipsync"].update(selected="rhubarb", phoneme_based=True), None, "labelled 'spectral'"),  # manifest claims Rhubarb
    (lambda m: m["lipsync"].update(phoneme_based=True), None, "phoneme_based"),                            # spectral sold as phonemes
    (lambda m: m["lipsync"].update(fallback=None), None, "without a recorded reason"),
    (lambda m: m.pop("lipsync"), None, "no valid lipsync record"),
    (lambda m: m["lipsync"].update(selected="auto"), None, "no valid lipsync record"),
])
def test_backend_counterexamples_fail(gen4, tmp_path, edit_manifest, edit_cues, needle):
    res = _cues_check(_copy(gen4, tmp_path), edit_manifest, edit_cues)
    assert res["status"] == "FAIL"
    found = res["problems"] + [p for ln in res["lines"] for p in ln.get("problems", [])]
    assert any(needle in p for p in found), found


def test_rhubarb_record_without_identity_fails_and_requested_override_is_rederived(gen4, tmp_path):
    def claim(mf):
        mf["film"]["overrides"] = {"lipsync": "rhubarb"}
        mf["lipsync"] = {**lipsync.select("rhubarb", _ident()).record(), "rhubarb": None}
    d = _copy(gen4, tmp_path)
    res = _cues_check(d, claim, lambda t: t.replace('"method": "spectral"', '"method": "rhubarb"'))
    assert res["status"] == "FAIL" and any("version/runtime digest" in p for p in res["problems"]), res["problems"]


def test_pre_a5_generation_is_still_verifiable_with_labels_unchecked(tmp_path):
    from test_av_acceptance import TWO, make_gen

    g = make_gen(tmp_path, TWO)                                     # schema 3, method "synthetic"
    exp = expect.build(g, json.loads((g / "manifest.json").read_text(encoding="utf-8")))
    res = V._check_cues(exp, {ln.clip_src: avaudio.decode(ln.wav) for ln in exp.lines if ln.wav})
    assert res["status"] == "PASS" and res["backend"]["recorded"] is False


# --------------------------------------------------------------------------------------------- Windows shim (NEW-A5-01)
@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only shim")
def test_shim_gives_rhubarb_a_short_copy_of_long_paths(tmp_path):
    deep = tmp_path / ("d" * 120) / ("e" * 120)
    deep.mkdir(parents=True)
    long_wav, short_wav = deep / "voice.wav", tmp_path / "s.wav"
    long_wav.write_bytes(b"RIFF long")
    short_wav.write_bytes(b"RIFF short")
    assert len(str(long_wav)) >= 260
    code = ("import json, sys, sitecustomize as s\n"
            "a = s._rhubarb_short_args(['rhubarb.exe', '-f', 'json', sys.argv[1], sys.argv[2], 'C:/no/such/' + 'x' * 250])\n"
            "print(json.dumps([a, open(a[3], 'rb').read().decode()]))\n")
    env = dict(os.environ, PYTHONPATH=str(ROOT / "compat" / "win"))
    out = subprocess.run([sys.executable, "-c", code, str(long_wav), str(short_wav)], capture_output=True, text=True, env=env, timeout=60)
    args, content = json.loads(out.stdout)
    assert args[:3] == ["rhubarb.exe", "-f", "json"] and len(args[3]) < 200 and content == "RIFF long"
    assert args[4] == str(short_wav) and args[5].startswith("C:/no/such/")            # short / non-file args unchanged
    assert not Path(args[3]).exists()                                                  # removed when that process exited


# --------------------------------------------------------------------------------------------- phi with neutral shapes
def _burst_audio(sr=16000):
    import numpy as np

    rng = np.random.default_rng(3)
    x = np.zeros(int(1.2 * sr))
    for a, b in ((0.1, 0.5), (0.7, 1.1)):                  # two voiced stretches
        x[int(a * sr):int(b * sr)] = rng.normal(0, 0.3, int(b * sr) - int(a * sr))
    return x, sr


def test_phi_default_is_the_a4_rule_and_neutral_shapes_are_left_out():
    x, sr = _burst_audio()
    # Open on both voiced stretches, but a closed-lip 'A' held over the middle of the second (a voiced bilabial)
    cues = [{"start": 0, "end": 0.1, "value": "X"}, {"start": 0.1, "end": 0.5, "value": "C"}, {"start": 0.5, "end": 0.7, "value": "X"},
            {"start": 0.7, "end": 0.8, "value": "C"}, {"start": 0.8, "end": 1.0, "value": "A"}, {"start": 1.0, "end": 1.1, "value": "C"},
            {"start": 1.1, "end": 1.2, "value": "X"}]
    a4 = V.cue_audio_agreement(x, sr, cues)
    assert a4 == V.cue_audio_agreement(x, sr, cues, neutral=frozenset())
    neutral = V.cue_audio_agreement(x, sr, cues, neutral=frozenset("A"))
    assert a4["phi"] < 0.75 < neutral["phi"]                # A during voicing counts against the cues only in the A4 rule
    late = [{**c, "start": min(1.2, c["start"] + 0.3), "end": min(1.2, c["end"] + 0.3)} for c in cues]
    late = [{"start": 0, "end": 0.3, "value": "X"}] + [c for c in late if c["end"] > c["start"]]
    assert V.cue_audio_agreement(x, sr, late, neutral=frozenset("A"))["phi"] < neutral["phi"] - 0.3
    only_a = [{"start": 0, "end": 1.2, "value": "A"}]
    assert V.cue_audio_agreement(x, sr, only_a, neutral=frozenset("A"))["phi"] == 0.0     # nothing left to correlate: never a pass
