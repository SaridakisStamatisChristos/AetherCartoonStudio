"""A6: doctor checks real requirements against aether.lock.json and fails (strict) on mismatch; never installs.
External tools are faked: these tests are hermetic and network-free."""
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from aethercartoon import doctor, lipsync, renderer
from aethercartoon.config import Settings
from aethercartoon.util import sha256_file

ENCODERS = """Encoders:
 V..... = Video
 ------
 V....D libx264              libx264 H.264 / AVC
 A....D aac                  AAC (Advanced Audio Coding)
 A....D pcm_f32le            PCM 32-bit floating point little-endian
"""
FILTERS = """Filters:
  T.. = Timeline support
 ... scale             V->V       Scale the input video size.
 ... fps               V->V       Force constant framerate.
 ... format            V->V       Convert the input video to one of the specified pixel formats.
 .S. xfade             VV->V      Cross fade one video with another video.
 ... acrossfade        N->A       Cross fade two input audio streams.
 ... concat            N->N       Concatenate audio and video streams.
 ... anullsrc          |->A       Null audio source, return empty audio frames.
 ... select            V->N       Select video frames to pass in output.
 ... tile              V->V       Tile several successive frames together.
"""


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    csb = tmp_path / "csb"
    (csb / "tools").mkdir(parents=True)
    (csb / "tools" / "scene.py").write_text("print('compile')\n")
    _git(tmp_path, "init", "-q", str(csb))
    _git(csb, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    _git(csb, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "x")
    models = tmp_path / "models"
    models.mkdir()
    s = Settings(char_root=csb, models_dir=models)
    head = s.char_commit()
    s.lock = {**s.lock, "dependencies": {**s.lock["dependencies"], "character-skill-build": {**s.lock["dependencies"]["character-skill-build"], "commit": head}}}
    for key in ("model", "voices"):
        f = models / s.lock["kokoro"][key]["file"]
        f.write_bytes(key.encode())
    s.lock["kokoro"] = {k: {**s.lock["kokoro"][k], "sha256": sha256_file(models / s.lock["kokoro"][k]["file"])} for k in ("model", "voices")} | \
        {k: v for k, v in s.lock["kokoro"].items() if k not in ("model", "voices")}
    chrome = tmp_path / "chrome.exe"
    chrome.write_bytes(b"chrome")
    monkeypatch.setattr(Settings, "chrome", lambda self: str(chrome))
    versions = {"node": "v22.17.0", "ffmpeg": "ffmpeg version 9.1-essentials_build-www.gyan.dev Copyright (c) 2000-2026", "ffprobe": "ffprobe version 9.1"}
    caps = {"-encoders": ENCODERS, "-filters": FILTERS}
    monkeypatch.setattr(doctor, "_first_line", lambda cmd: versions.get(Path(cmd[0]).stem))
    monkeypatch.setattr(doctor, "_run", lambda cmd, timeout=60: SimpleNamespace(returncode=0, stdout=caps.get(cmd[-1], ""), stderr=""))
    monkeypatch.setattr(doctor, "chrome_starts", lambda c: (True, "headless start ok"))
    monkeypatch.setattr(lipsync, "identify", lambda s: None)
    monkeypatch.setattr(renderer, "identity", lambda s, full=True: {"ok": True, "problem": None, "dir": "rt", "lock_sha256": "a" * 64,
                                                                     "cli_tree": {"sha256": "b" * 64}, "browser": {"version": "152", "tree": {"sha256": "c" * 64}}})
    return SimpleNamespace(s=s, csb=csb, models=models, versions=versions, caps=caps, monkeypatch=monkeypatch)


def _row(rows, name):
    return next(r for r in rows if r.name.strip() == name)


def test_healthy_install_passes_every_checked_row(env):
    rows, snap = doctor.checks(env.s)
    for name in ("node", "ffmpeg", "chrome", "character-skill-build", "pinned commit", "clean", "kokoro model", "kokoro voices", "hyperframes 0.9.52"):
        assert _row(rows, name).ok, (name, _row(rows, name).detail)
    assert snap["lock_sha256"] and snap["character_skill_build"]["commit"] == env.s.char_commit()
    assert any(p.startswith("pytest==") for p in snap["python"]["packages"])


@pytest.mark.parametrize("case", ["missing", "mismatch"])
def test_missing_or_mismatched_model_fails(env, case):
    f = env.models / env.s.lock["kokoro"]["model"]["file"]
    f.unlink() if case == "missing" else f.write_bytes(b"other bytes")
    r = _row(doctor.checks(env.s)[0], "kokoro model")
    assert not r.ok and r.required and ("missing" in r.detail if case == "missing" else "!= lock" in r.detail)


def test_missing_codec_or_filter_fails(env):
    env.caps["-encoders"] = ENCODERS.replace("libx264", "libx265")
    env.caps["-filters"] = FILTERS.replace(" xfade ", " xfadeX ")
    r = _row(doctor.checks(env.s)[0], "ffmpeg")
    assert not r.ok and "libx264" in r.detail and "xfade" in r.detail


def test_old_ffmpeg_or_node_fails(env):
    env.versions["ffmpeg"] = "ffmpeg version 9.0.2-essentials_build-www.gyan.dev"
    env.versions["node"] = "v20.11.0"
    rows = doctor.checks(env.s)[0]
    assert not _row(rows, "ffmpeg").ok and not _row(rows, "node").ok


def test_missing_ffmpeg_or_browser_fails(env):
    env.versions.pop("ffmpeg")
    env.monkeypatch.setattr(doctor, "chrome_starts", lambda c: (False, "exit 1"))
    rows = doctor.checks(env.s)[0]
    assert not _row(rows, "ffmpeg").ok and not _row(rows, "chrome").ok


def test_unpinned_or_dirty_fork_fails_strict_and_warns_dev(env):
    (env.csb / "tools" / "scene.py").write_text("print('locally patched')\n")      # dirty relevant file
    env.s.lock["dependencies"]["character-skill-build"]["commit"] = "0" * 40         # and not the pinned commit
    rows, snap = doctor.checks(env.s)
    assert _row(rows, "pinned commit").status == "FAIL" and _row(rows, "clean").status == "FAIL" and not snap["pass"]
    rows = doctor.checks(env.s, dev=True)[0]
    assert _row(rows, "pinned commit").status == "warn" and _row(rows, "clean").status == "warn"


def test_doctor_never_installs(env, monkeypatch):
    calls = []
    monkeypatch.setattr(renderer, "install", lambda *a, **k: calls.append("renderer"))
    monkeypatch.setattr(lipsync, "install", lambda *a, **k: calls.append("rhubarb"))
    monkeypatch.setattr(renderer, "identity", lambda s, full=True: {"ok": False, "problem": "HyperFrames runtime not installed at x: run `aether install-renderer`"})
    rows = doctor.checks(env.s)[0]
    assert calls == [] and _row(rows, "hyperframes 0.9.52").status == "FAIL"


@pytest.mark.parametrize("text,want", [("ffmpeg version 6.1.1-3ubuntu5 Copyright", (6, 1, 1)), ("ffmpeg version 9.1-full_build-www.gyan.dev", (9, 1)),
                                       ("ffmpeg version n7.1 Copyright", (7, 1)), ("v22.17.0", (22, 17, 0)), ("ffmpeg version N-118000-gabc", None), (None, None)])
def test_parse_version(text, want):
    assert doctor.parse_version(text) == want


def test_capability_parser_reads_real_layout():
    enc, fil = doctor.ffmpeg_capabilities(ENCODERS, FILTERS)
    assert {"libx264", "aac", "pcm_f32le"} <= enc and {"xfade", "anullsrc", "tile"} <= fil and "=" not in enc
