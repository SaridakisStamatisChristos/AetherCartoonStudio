"""Real end-to-end (A1 / AC-19): examples/films/hello.screenplay.json through real Kokoro, the real
character compiler, the real HyperFrames CLI and FFmpeg, in ISOLATED cache/build/output roots.

  cold run : asserts Kokoro synthesized every line and HyperFrames rendered (no stage reused), verify passes
  warm run : same inputs, asserts every stage is reused and nothing is synthesized or rendered

Opt-in because it needs the full installation:
    $env:AETHER_INTEGRATION = '1'; python -m pytest tests/test_integration.py -q
CI release/integration jobs also set AETHER_REQUIRE_E2E=1: then a missing prerequisite FAILS instead of skipping.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aethercartoon import renderer, screenplay
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer
from aethercartoon.util import sha256_file
from aethercartoon.verify import verify_film

ROOT = Path(__file__).resolve().parent.parent
HELLO = ROOT / "examples" / "films" / "hello.screenplay.json"
REQUIRED = os.environ.get("AETHER_REQUIRE_E2E") == "1"
ENABLED = REQUIRED or os.environ.get("AETHER_INTEGRATION") == "1"
pytestmark = pytest.mark.skipif(not ENABLED, reason="set AETHER_INTEGRATION=1 to run (AETHER_REQUIRE_E2E=1 makes it mandatory)")


def _missing_prerequisites(s: Settings) -> list[str]:
    missing = []
    if not (s.char_root / "tools" / "scene.py").is_file():
        missing.append(f"character-skill-build at {s.char_root}")
    for p in (s.model_path, s.voices_path):
        if not p.is_file():
            missing.append(str(p))
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            missing.append(tool)
    if not s.chrome():
        missing.append("Chrome/Chromium")
    return missing


@pytest.fixture()
def isolated(tmp_path):
    s = Settings(cache_dir=tmp_path / "cache", build_dir=tmp_path / "build", output_dir=tmp_path / "out")
    missing = _missing_prerequisites(s)
    if missing:
        (pytest.fail if REQUIRED else pytest.skip)(f"E2E prerequisites missing: {missing}")
    return s, tmp_path


def test_hello_cold_then_warm(isolated):
    s, tmp = isolated
    out = tmp / "out" / "hello"

    cold = Producer(s).produce(screenplay.load(HELLO, s), out)
    sc = cold["scenes"][0]
    assert cold["speech_stats"]["synthesized"] == 2 and cold["speech_stats"]["reused"] == 0, "Kokoro did not synthesize"
    assert sc["reused"] == {"compile": False, "render": False, "normalize": False}, "cold run reused a stage"
    assert not any(sp["cached"] for sp in sc["speech"])
    gen = Path(cold["published"]["dir"])
    assert cold["published"]["state"] == "verified" and (out / "CURRENT.json").is_file()
    render_logs = list((gen / "logs").glob("*.render.log"))
    assert len(render_logs) == 1, "expected exactly one renderer invocation"
    render_log = render_logs[0].read_text(encoding="utf-8")
    entry = str(renderer.install_dir(s) / renderer.ENTRY)
    assert entry in render_log and " render " in render_log, "the locked HyperFrames runtime was not invoked"
    assert "npx" not in render_log.splitlines()[0], "rendered through npx (A6: locked runtime only)"
    rt = cold["provenance"]["renderer"]
    assert rt["ok"] and rt["lock_sha256"] == renderer.lock_sha256(s), "render not bound to the verified runtime"
    assert len(list((tmp / "cache" / "renders").glob("*.mp4"))) == 1
    assert len(list((tmp / "cache" / "speech").glob("*.wav"))) == 2

    report = verify_film(out, screenplay.load(HELLO, s).library)
    failed = {k: v for k, v in report["checks"].items() if not v["pass"]}
    assert report["pass"], failed
    assert report["checks"]["format"]["width"] == 1280 and report["checks"]["format"]["fps"] == 24
    assert len(cold["output"]["lines"]) == 2

    warm = Producer(s).produce(screenplay.load(HELLO, s), out)
    assert warm["speech_stats"]["synthesized"] == 0 and warm["speech_stats"]["reused"] == 2
    assert warm["scenes"][0]["reused"] == {"compile": True, "render": True, "normalize": True}
    warm_gen = Path(warm["published"]["dir"])
    assert warm_gen != gen and not list((warm_gen / "logs").glob("*.render.log")), "warm run invoked the renderer"
    assert gen.is_dir(), "the previous generation must survive"
    assert verify_film(out, screenplay.load(HELLO, s).library)["pass"]

    dest = os.environ.get("AETHER_E2E_ARTIFACTS")
    if dest:                                    # CI evidence: small reports only (no media)
        Path(dest).mkdir(parents=True, exist_ok=True)
        for name in ("manifest.json", "verify.json", "film.srt"):
            shutil.copy(warm_gen / name, Path(dest) / name)
        (Path(dest) / "manifest-cold.json").write_text(json.dumps(cold, indent=2), encoding="utf-8")


def _png(color: tuple, size=16) -> bytes:
    import struct
    import zlib

    raw = b"".join(b"\x00" + bytes(color) * size for _ in range(size))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 0)) + chunk(b"IEND", b"")


def test_selective_rebuild_corruption_recovery_and_force(isolated):
    """A2 / G2 on the real toolchain: two scenes, only scene "b" uses an image.
    edit image bytes (same size + mtime) -> only b recompiles/renders; unrelated file -> nothing rebuilt;
    a flipped byte in a cached render -> quarantined and only that render redone; --force -> every stage redone."""
    s, tmp = isolated
    sp_dir = tmp / "sp"
    sp_dir.mkdir()
    data = json.loads(HELLO.read_text(encoding="utf-8"))
    data["id"], data["transition"] = "assets-e2e", {"kind": "cut"}
    b = json.loads(json.dumps(data["scenes"][0]))
    b["id"], b["background"] = "b", {**b["background"], "image": "bg.png"}
    data["scenes"].append(b)
    sp = sp_dir / "assets.screenplay.json"
    sp.write_text(json.dumps(data), encoding="utf-8")
    img = sp_dir / "bg.png"
    img.write_bytes(_png((220, 40, 40)))
    out = tmp / "out" / "assets-e2e"

    def produce(**kw):
        return Producer(s, **kw).produce(screenplay.load(sp, s), out)

    def reused(m):
        return {sc["id"]: sc["reused"] for sc in m["scenes"]}

    cold = produce()
    assert reused(cold) == {"hello": {"compile": False, "render": False, "normalize": False},
                            "b": {"compile": False, "render": False, "normalize": False}}
    assert cold["scenes"][1]["assets"][0]["field"] == "scenes[1].background.image"

    st = img.stat()
    img.write_bytes(_png((40, 40, 220)))
    os.utime(img, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert img.stat().st_size == st.st_size
    edited = produce()
    assert reused(edited)["hello"] == {"compile": True, "render": True, "normalize": True}
    assert reused(edited)["b"] == {"compile": False, "render": False, "normalize": False}
    assert edited["speech_stats"]["synthesized"] == 0
    assert edited["scenes"][1]["assets"][0]["sha256"] != cold["scenes"][1]["assets"][0]["sha256"]

    (sp_dir / "notes.txt").write_text("unrelated", encoding="utf-8")
    assert all(all(v.values()) for v in reused(produce()).values()), "unrelated file caused a rebuild"

    obj = s.cache_dir / "renders" / f"{edited['scenes'][0]['render_key']}.mp4"
    raw = bytearray(obj.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    obj.write_bytes(bytes(raw))
    healed = produce()
    assert reused(healed)["hello"] == {"compile": True, "render": False, "normalize": True}   # same bytes again -> same part key
    assert reused(healed)["b"] == {"compile": True, "render": True, "normalize": True}
    assert any(e["event"] == "quarantined" and e["stage"] == "renders" for e in healed["cache_events"])
    assert verify_film(out, screenplay.load(sp, s).library)["pass"]

    forced = produce(force=True)
    assert all(not any(v.values()) for v in reused(forced).values())
    assert forced["speech_stats"]["synthesized"] == 4 and forced["speech_stats"]["reused"] == 0
    assert forced["release_qualified"] is True


_SPEAK = """
import sys
from pathlib import Path
from aethercartoon.config import Settings
from aethercartoon.tts import SpeechEngine
eng = SpeechEngine(Settings(cache_dir=Path(sys.argv[1])))
print(eng.speak(sys.argv[-1], "af_heart").path.read_bytes().hex() if len(sys.argv) == 3 else
      [eng.speak(t, "af_heart") for t in sys.argv[2:-1]] and eng.speak(sys.argv[-1], "af_heart").path.read_bytes().hex())
"""


def test_real_kokoro_speech_is_reproducible_across_processes_and_order(isolated):
    """A6 / NEW-A5-06: the real Kokoro graph has random ops; the same request must give the same WAV bytes in a
    fresh process and after other lines were synthesized in the same session (separate caches, no reuse)."""
    s, tmp = isolated
    line = "Reproducible speech, line one."

    def run(cache, *texts):
        p = subprocess.run([sys.executable, "-c", _SPEAK, str(tmp / cache), *texts], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", timeout=600)
        assert p.returncode == 0, p.stderr[-2000:]
        return p.stdout.strip().splitlines()[-1]

    alone = run("c1", line)
    after = run("c2", "A different line spoken first.", "And a second one.", line)
    again = run("c3", line)
    assert alone == again, "same request differs across processes"
    assert alone == after, "a line's audio depends on what the session spoke before"


def _cli(s: Settings, *args, wait=True):
    env = dict(os.environ, AETHER_CACHE=str(s.cache_dir), AETHER_BUILD=str(s.build_dir), PYTHONUTF8="1")
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    p = subprocess.Popen([sys.executable, "-m", "aethercartoon", *map(str, args)], cwd=ROOT, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **kw)
    if wait:
        out, _ = p.communicate(timeout=1800)
        return p.returncode, out
    return p


def _kill_tree(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        import signal
        os.killpg(p.pid, signal.SIGKILL)
    p.wait(timeout=60)


def _processes_mentioning(text: str) -> list[str]:
    if os.name == "nt":
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              f"Get-CimInstance Win32_Process | Where-Object {{ $_.ProcessId -ne $PID -and $_.CommandLine -like '*{text}*' }} | ForEach-Object {{ $_.ProcessId }}"],
                             capture_output=True, text=True).stdout
    else:
        out = subprocess.run(["pgrep", "-f", text], capture_output=True, text=True).stdout
    return [x for x in out.split() if x.strip() and x.strip() != str(os.getpid())]


def _render_logs(out: Path) -> int:
    return sum(len(list((g / "logs").glob("*.render.log"))) for g in (out / "generations").glob("*"))


def test_concurrency_kill_resume_failed_verification_portability(isolated, monkeypatch):
    """A3 / G3 on the real toolchain."""
    s, tmp = isolated
    sp = tmp / "hello.screenplay.json"
    sp.write_text(HELLO.read_text(encoding="utf-8"), encoding="utf-8")
    out1, out2 = tmp / "out" / "one", tmp / "out" / "two"

    # 1. three concurrent jobs: two on the same output (serialized by the output lock), one on another output
    #    (stage locks): the scene is rendered exactly once, every job succeeds, both outputs end coherent.
    jobs = [_cli(s, "produce", sp, "--out", o, wait=False) for o in (out1, out1, out2)]
    results = [p.communicate(timeout=1800) for p in jobs]
    assert [p.returncode for p in jobs] == [0, 0, 0], [r[0][-800:] for r in results]
    assert _render_logs(out1) + _render_logs(out2) == 1, "the shared scene was rendered more than once"
    assert len(list((out1 / "generations").glob("*"))) == 2 and len(list((out2 / "generations").glob("*"))) == 1
    for o in (out1, out2):
        pointer = json.loads((o / "CURRENT.json").read_text(encoding="utf-8"))
        gen = o / pointer["generation"]
        assert sha256_file(gen / "film.mp4") == pointer["film_sha256"]
        assert verify_film(o, write=False)["pass"]
    assert not list((tmp / "cache").rglob("*.partial*")), "temporary files left behind"

    # 2. kill a job mid-render (new fps -> new render key), then resume.
    out3 = tmp / "out" / "three"
    p = _cli(s, "produce", sp, "--fps", "12", "--out", out3, wait=False)
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline and not list((tmp / "build" / "compositions").glob("*.render")):
        time.sleep(0.5)
    assert list((tmp / "build" / "compositions").glob("*.render")), "render never started"
    time.sleep(3)
    _kill_tree(p)
    time.sleep(2)
    assert not _processes_mentioning(tmp.name), "orphan processes survived the killed job"
    assert not (out3 / "CURRENT.json").exists() and list((out3 / ".candidates").glob("*")), "killed job must not publish"
    recorded = {json.loads(r.read_text())["key"] for r in (tmp / "cache" / "renders").glob("*.json")}
    code, log_text = _cli(s, "produce", sp, "--fps", "12", "--out", out3)
    assert code == 0, log_text[-1500:]
    assert "speech cached" in log_text and "speech new" not in log_text
    assert len({json.loads(r.read_text())["key"] for r in (tmp / "cache" / "renders").glob("*.json")} - recorded) == 1
    assert verify_film(out3, write=False)["pass"]

    # 3. a verification failure never replaces the published film.
    before = (out2 / "CURRENT.json").read_text(encoding="utf-8")
    import aethercartoon.verify as V
    monkeypatch.setattr(V, "verify_film", lambda *a, **k: {"pass": False, "film": "x", "checks": {"forced": {"pass": False}}})
    failed = Producer(s).produce(screenplay.load(sp, s), out2)
    monkeypatch.undo()
    assert failed["published"]["state"] == "failed" and (out2 / "CURRENT.json").read_text(encoding="utf-8") == before
    assert list((out2 / "failed").glob("*/film.mp4"))

    # 4. portability: a generation copied to another root verifies there (relative paths, own library snapshot).
    copy = tmp / "elsewhere" / "gen"
    shutil.copytree(out2 / json.loads(before)["generation"], copy)
    assert verify_film(copy, write=False)["pass"]
    assert not any(str(tmp) in str(v) for v in json.loads((copy / "manifest.json").read_text())["output"].values() if isinstance(v, str))
    # A10 / SEC-3: the published manifest and verify report carry no local absolute path (user name, project root).
    for name in ("manifest.json", "verify.json"):
        blob = json.dumps(json.loads((copy / name).read_text(encoding="utf-8")))
        for local in (str(tmp), str(ROOT), str(Path.home())):
            assert json.dumps(local)[1:-1] not in blob, (name, local)

    # 5. optional sidecars switched off: the new generation has none (no stale film.srt / film.jpg).
    d = json.loads(sp.read_text(encoding="utf-8"))
    d["subtitles"], d["poster"] = False, False
    sp.write_text(json.dumps(d), encoding="utf-8")
    m = Producer(s).produce(screenplay.load(sp, s), out2)
    gen = Path(m["published"]["dir"])
    assert m["published"]["state"] == "verified" and not (gen / "film.srt").exists() and not (gen / "film.jpg").exists()
    assert m["verification"]["checks"]["sidecars"]["pass"]


# ------------------------------------------------------------------------------------------ A4: audiovisual acceptance
A4 = ROOT / "tests" / "fixtures" / "a4"


def _keep_evidence(label: str, m: dict) -> None:
    """Before any assertion: keep the verification report (and, for a film that was not published, the film itself) as
    a CI artifact, so a failure on a fresh runner can be diagnosed afterwards."""
    dest = os.environ.get("AETHER_E2E_ARTIFACTS")
    if not dest:
        return
    d = Path(dest) / "productions"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{label}.verify.json").write_text(json.dumps(m.get("verification"), indent=1, default=str), encoding="utf-8")
    if m["published"]["state"] != "verified":
        gen = Path(m["published"]["dir"])
        for f in ("film.mp4", "manifest.json"):
            if (gen / f).is_file():
                shutil.copy2(gen / f, d / f"{label}.{f}")


def _statuses(report: dict) -> dict:
    return {k: v["status"] for k, v in report["checks"].items()}


def test_a4_positive_fixtures_and_negative_controls(isolated):
    """Real renders: hello (two speakers), a4-acceptance (narrator, simultaneous speech, fade, quiet scene) and
    a4-silent (no dialogue at all) must PASS with the right NOT_APPLICABLE scopes; then every negative control
    (tests/a4_mutants.py), including a real mouth-disconnected re-render and a real wrong-voice recording, must FAIL
    the checks it targets."""
    import a4_mutants as M

    s, tmp = isolated
    films = {}
    for name, sp in (("hello", HELLO), ("acceptance", A4 / "acceptance.screenplay.json"), ("silent", A4 / "silent.screenplay.json")):
        m = Producer(s).produce(screenplay.load(sp, s), tmp / "out" / name)
        _keep_evidence(f"a4-{name}", m)
        rep = m["verification"]
        assert m["published"]["state"] == "verified", (name, _statuses(rep))
        films[name] = (Path(m["published"]["dir"]), rep)

    st = _statuses(films["acceptance"][1])
    assert st.pop("sfx") == "NOT_APPLICABLE", st          # A8: the acceptance film declares no sound effects
    assert all(v == "PASS" for v in st.values()), st
    acc = films["acceptance"][1]["checks"]
    assert {x["who"]: x["status"] for x in acc["mouth"]["lines"]}["narrator"] == "NOT_APPLICABLE"
    assert sum(x["status"] == "PASS" for x in acc["mouth"]["lines"]) == 4
    assert all(x["ncc"] >= 0.99 for x in acc["dialogue"]["lines"]), acc["dialogue"]["lines"]
    st = _statuses(films["silent"][1])
    assert st["dialogue"] == st["cues"] == st["mouth"] == "NOT_APPLICABLE" and st["audio_mix"] == "PASS", st
    assert films["silent"][1]["checks"]["audio_mix"]["expected_silence"] is True
    assert all(v in ("PASS", "NOT_APPLICABLE") for v in st.values()), st

    results, missed = {}, []
    hello_gen = films["hello"][0]
    cases = [(n, hello_gen, ()) for n in M.MUTANTS if n not in M.SFX_MUTANTS]   # A8: sound-effect mutants need sounds (A8 test)
    cases += [("wrong_recording", hello_gen, (M.other_voice_recording(hello_gen, s),))]
    cases += [("video_from", hello_gen, (M.disconnected_mouth_film(hello_gen, tmp / "dm", s),))]
    cases += [(n, films["acceptance"][0], ()) for n in ("tone_added", "shifted", "srt_end_later", "truncated", "frozen_pan", "wrong_actor")]
    cases += [(n, films["silent"][0], ()) for n in ("tone_added", "truncated", "frozen", "frozen_pan", "rig_changed", "wrong_fps")]
    for n, gen, args in cases:
        label = f"{gen.parent.parent.name}/{'disconnected_mouth' if n == 'video_from' else n}"
        d = M.make(gen, tmp / "mut" / label.replace("/", "-"), n, *args)
        rep = verify_film(d, sheet=False, write=False)
        want = M.EXPECT_FAIL["disconnected_mouth" if n == "video_from" else n]
        if "silent" in label:
            want = want - {"mouth", "dialogue", "cues"}     # NOT_APPLICABLE without dialogue
        failed = {k for k, v in rep["checks"].items() if v["status"] == "FAIL"}
        results[label] = {"status": rep["status"], "failed": sorted(failed), "expected": sorted(want)}
        if rep["status"] != "FAIL" or not want <= failed:
            missed.append(label)
    with pytest.raises(Exception, match="unreadable"):
        verify_film(M.make(hello_gen, tmp / "mut" / "manifest", "manifest_corrupt"), write=False)

    dest = os.environ.get("AETHER_E2E_ARTIFACTS")
    if dest:
        Path(dest).mkdir(parents=True, exist_ok=True)
        (Path(dest) / "a4-negative-controls.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
        for name, (gen, rep) in films.items():
            (Path(dest) / f"a4-{name}.verify.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    assert not missed, {k: results[k] for k in missed}


# ============================================================================================ A5 / G5
A5 = ROOT / "tests" / "fixtures" / "a5"


def _cue_methods(d: Path) -> set:
    import re

    out = set()
    for f in d.rglob("*.cues.js"):
        m = re.search(r"=\s*(\{.*\})\s*;?\s*$", f.read_text(encoding="utf-8"), re.S)
        out.add(json.loads(m.group(1))["metadata"].get("method"))
    return out


def _cue_digests(gen: Path) -> dict:
    return {f.name: sha256_file(f)[:16] for f in sorted(gen.rglob("*.cues.js"))}


def test_a8_sound_effects_real_film_and_negative_controls(isolated):
    """A8 / NEW-A8-02: a real one-scene film with per-action sound effects (generated by scripts/bench/sfx.py, so no
    binary fixture) is produced, verified (sfx PASS: binding + schedule vs the probed action steps + audio) and
    published; every sound-effect negative control (a4_mutants.SFX_MUTANTS) on it must FAIL its intended check."""
    import importlib.util

    import a4_mutants as M

    s, tmp = isolated
    spec = importlib.util.spec_from_file_location("sfx_gen", ROOT / "scripts" / "bench" / "sfx.py")
    sfx_gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sfx_gen)
    src = tmp / "src"
    sfx_gen.write_all(src / "sfx")
    doc = json.loads(HELLO.read_text(encoding="utf-8"))
    doc["id"], doc["title"] = "sfx", "Sound effects (A8 E2E)"
    scene = doc["scenes"][0]
    scene["script"].append({"who": "grandpa", "do": ["nod"], "dur": 2.0})
    scene["sounds"] = {"wave": "sfx/whoosh.wav", "grandpa.nod": {"file": "sfx/tick.wav", "volume": 0.6, "at": 0.1}}
    sp = src / "sfx.screenplay.json"
    sp.write_text(json.dumps(doc), encoding="utf-8")

    m = Producer(s).produce(screenplay.load(sp, s), tmp / "out" / "sfx")
    _keep_evidence("a8-sfx", m)
    rep = m["verification"]
    assert m["published"]["state"] == "verified", _statuses(rep)
    sfx = rep["checks"]["sfx"]
    assert sfx["status"] == "PASS" and sfx["clips"] >= 2, sfx
    assert {k for a in sfx["audio"] for k in a["keys"]} == {"wave", "grandpa.nod"}, sfx["audio"]
    assert all(x["status"] == "PASS" and x["matched"] == x["expected"] == x["clips"] for x in sfx["schedule"]), sfx["schedule"]
    gen = Path(m["published"]["dir"])
    missed = []
    for name in M.SFX_MUTANTS:
        bad = verify_film(M.make(gen, tmp / "mut" / name, name), sheet=False, write=False)
        failed = {k for k, v in _statuses(bad).items() if v == "FAIL"}
        if not M.EXPECT_FAIL[name] <= failed:
            missed.append((name, sorted(M.EXPECT_FAIL[name] - failed), _statuses(bad)))
    assert not missed, missed


def test_a5_lipsync_backends(isolated):
    """Real renders with the pinned Rhubarb: forced rhubarb / forced spectral on the same speech (a5-phonemes: male and
    female voices, plosives, labiodentals, vowels, punctuation, non-ASCII, a pause, simultaneous speakers), auto on
    a4-acceptance (narrator + simultaneous speech) and amplitude (compile only). Each selection is recorded and keyed;
    Rhubarb films pass the unchanged A4 oracles (structure, cue/audio phi, rendered mouth); A4 and A5 negative controls
    fail on a Rhubarb film; the Rhubarb build root is deep enough to exceed MAX_PATH on Windows (NEW-A5-01); a strict
    rhubarb request without Rhubarb fails clearly and produces nothing."""
    import a4_mutants as M
    from aethercartoon import lipsync

    s, tmp = isolated
    ident = lipsync.identify(s)
    if not (ident and ident["pinned"]):
        (pytest.fail if REQUIRED else pytest.skip)(f"pinned Rhubarb not available ({ident and ident['problem']}); run: aether install-rhubarb")

    # Deep build root: Rhubarb's input (build/compositions/.<64-hex key>.<pid>.<ns>.out/<who>-<24 hex>.wav) is >= 260 chars.
    pad = max(1, 132 - len(str(tmp / "build")) - 1)
    deep = Settings(cache_dir=s.cache_dir, build_dir=tmp / ("p" * pad) / "build", output_dir=s.output_dir)
    assert len(str(deep.build_dir)) >= 125

    runs = {}
    for name, sp, backend, st in (("phonemes-rhubarb", A5 / "phonemes.screenplay.json", "rhubarb", deep),
                                  ("phonemes-spectral", A5 / "phonemes.screenplay.json", "spectral", s),
                                  ("acceptance-auto", A4 / "acceptance.screenplay.json", None, s)):
        m = Producer(st).produce(screenplay.load(sp, st, {"lipsync": backend}), tmp / "out" / name)
        _keep_evidence(f"a5-{name}", m)
        if name == "phonemes-spectral" and m["published"]["state"] != "verified":
            # NEW-A5-04: spectral cues for "Yes!" open the mouth ~0.1 s of 0.8 s; a TRUE cue failure (never published).
            # Allowed only for that line and that reason; every other check must pass.
            st_ = _statuses(m["verification"])
            bad = [x for x in m["verification"]["checks"]["cues"]["lines"] if x["status"] != "PASS"]
            assert {k for k, v in st_.items() if v == "FAIL"} == {"cues"} and [x["text"] for x in bad] == ["Yes!"], (st_, bad)
            assert all("phi" in p for p in bad[0]["problems"]), bad
        else:
            assert m["published"]["state"] == "verified", (name, _statuses(m["verification"]))
        runs[name] = (Path(m["published"]["dir"]), m)

    rh, sp_, auto = (runs[k][1] for k in ("phonemes-rhubarb", "phonemes-spectral", "acceptance-auto"))
    assert rh["lipsync"]["requested"] == rh["lipsync"]["selected"] == "rhubarb" and rh["lipsync"]["phoneme_based"]
    assert rh["lipsync"]["rhubarb"]["pinned"] and rh["lipsync"]["rhubarb"]["version"] == "1.14.0"
    assert sp_["lipsync"] == {**sp_["lipsync"], "requested": "spectral", "selected": "spectral", "phoneme_based": False, "fallback": None}
    assert auto["lipsync"]["requested"] == "auto" and auto["lipsync"]["selected"] == "rhubarb" and auto["lipsync"]["fallback"] is None
    assert _cue_methods(runs["phonemes-rhubarb"][0]) == {"rhubarb"} and _cue_methods(runs["phonemes-spectral"][0]) == {"spectral"}
    assert _cue_methods(runs["acceptance-auto"][0]) == {"rhubarb"}
    # Same speech (sample set), different backend -> different compile key; render and film keys follow.
    speech = lambda m: [c["sha256"] for sc in m["scenes"] for c in sc["speech"]]  # noqa: E731
    assert speech(rh) == speech(sp_) and rh["scenes"][0]["compile_key"] != sp_["scenes"][0]["compile_key"]
    assert rh["output"]["sha256"] != sp_["output"]["sha256"]
    for name, (gen, m) in runs.items():
        c = m["verification"]["checks"]
        assert c["cues"]["backend"]["selected"] == m["lipsync"]["selected"], (name, c["cues"])
        assert c["cues"]["status"] == "PASS" or name == "phonemes-spectral", (name, c["cues"])
        assert c["mouth"]["status"] == "PASS", (name, c["mouth"])
    phon_mouth = runs["phonemes-rhubarb"][1]["verification"]["checks"]["mouth"]["lines"]
    assert sum(x["status"] == "PASS" for x in phon_mouth) == 8, phon_mouth             # 8 visible spoken lines incl. both 'together'

    # amplitude: compile only (dry run), forced, never Rhubarb even though it is installed
    amp = Settings(cache_dir=s.cache_dir, build_dir=tmp / "build-amp", output_dir=s.output_dir)
    Producer(amp, dry_run=True).produce(screenplay.load(HELLO, amp, {"lipsync": "amplitude"}))
    assert _cue_methods(amp.build_dir / "compositions") == {"amplitude"}

    # Negative controls on the Rhubarb film (A4 oracles + A5 backend record)
    gen = runs["phonemes-rhubarb"][0]
    names = ("cues_delayed", "stale_cue_file", "frozen", "frozen_pan", "swapped", "shifted", "tone_added", "srt_end_later",
             "cue_backend_relabelled", "lipsync_record_claims_phonemes")
    cases = [(n, ()) for n in names] + [("video_from", (M.disconnected_mouth_film(gen, tmp / "dm", s),))]
    results, missed = {}, []
    for n, args in cases:
        label = "disconnected_mouth" if n == "video_from" else n
        d = M.make(gen, tmp / "mut5" / label, n, *args)
        rep = verify_film(d, sheet=False, write=False)
        failed = {k for k, v in rep["checks"].items() if v["status"] == "FAIL"}
        results[label] = {"status": rep["status"], "failed": sorted(failed), "expected": sorted(M.EXPECT_FAIL[label])}
        if rep["status"] != "FAIL" or not M.EXPECT_FAIL[label] <= failed:
            missed.append(label)

    # Strict: Rhubarb requested on a machine without it -> clear error, nothing produced
    env = {k: v for k, v in os.environ.items() if k != "RHUBARB"}
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if not (Path(p) / lipsync.exe_name()).is_file())
    env.update(AETHER_RHUBARB_DIR=str(tmp / "no-rhubarb"), AETHER_CACHE=str(s.cache_dir), AETHER_BUILD=str(tmp / "build-strict"), PYTHONUTF8="1")
    p = subprocess.run([sys.executable, "-m", "aethercartoon", "produce", str(HELLO), "--lipsync", "rhubarb", "--out", str(tmp / "out" / "strict")],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    assert p.returncode == 1 and "Rhubarb Lip Sync is not installed" in p.stderr and "install-rhubarb" in p.stderr, (p.returncode, p.stderr[-500:])
    assert not (tmp / "out" / "strict").exists() and not (tmp / "build-strict" / "compositions").exists()

    dest = os.environ.get("AETHER_E2E_ARTIFACTS")
    if dest:
        Path(dest).mkdir(parents=True, exist_ok=True)
        summary = {name: {"lipsync": m["lipsync"], "compile_keys": [x["compile_key"] for x in m["scenes"]], "film_sha256": m["output"]["sha256"],
                          "cue_sha256_16": _cue_digests(g), "statuses": _statuses(m["verification"]),
                          "mouth": [(x["who"], x.get("r"), x.get("contrast"), x["status"]) for x in m["verification"]["checks"]["mouth"]["lines"]],
                          "cue_phi": [(x["who"], (x.get("audio_agreement") or {}).get("phi")) for x in m["verification"]["checks"]["cues"]["lines"]]}
                   for name, (g, m) in runs.items()}
        (Path(dest) / "a5-lipsync.json").write_text(json.dumps({"runs": summary, "negatives": results}, indent=1, default=str), encoding="utf-8")
    assert not missed, {k: results[k] for k in missed}


def test_voice_index_equals_kokoro_get_voices():
    """A7: SpeechEngine.voices() reads the voices archive without loading the ONNX model; it must list exactly what the
    real kokoro_onnx session reports (needs the provisioned model, hence an integration test)."""
    from kokoro_onnx import Kokoro

    from aethercartoon import tts

    s = Settings()
    if not (s.voices_path.is_file() and s.model_path.is_file()):
        (pytest.fail if REQUIRED else pytest.skip)("Kokoro model not provisioned")
    assert tts.SpeechEngine(s).voices() == sorted(Kokoro(str(s.model_path), str(s.voices_path)).get_voices())


def test_foundry_flat_camera_bridge_actual_pinned_sdk(isolated):
    """Both supported E2E runners exercise real Foundry ingress and native cuts.

    This is compile/probe qualification; the existing real-render gates and C6
    acceptance film remain separate. No transport/renderer mocks or providers.
    """
    from aethercartoon.cast_catalog import load_catalog
    from aethercartoon.flat_shot_context import inspect_flat
    from aethercartoon.probe import probe_composition

    s,tmp=isolated
    catalog=load_catalog(s)
    pin=next(r['pin'] for r in catalog.characters.values() if r['pin']['characterId']=='ace_b7_amira')
    library={'amira':{'foundry':pin,'height':350,'voice':'af_heart'}}
    document={'id':'sdk-bridge','output':{'fps':24,'lipsync':'rhubarb'},
              'scenes':[{'id':'one','characters':[{'name':'amira','x':960}],'camera':{'kind':'face','duration':0,'lead':.25},
                         'script':[{'who':'amira','say':'Hello.','shot':'face'},
                                   {'who':'amira','do':[['idle',1]],'shot':'wide'}]}]}
    source=tmp/'screenplay.json';source.write_text(json.dumps(document),encoding='utf-8')
    Producer(s,dry_run=True).produce(screenplay.parse(document,s,library=library,source=source),tmp/'film')
    comps=list((s.build_dir/'compositions').iterdir());assert len(comps)==1
    ctx=inspect_flat(comps[0],24,catalog,chrome=s.chrome())
    shots=ctx['native_shots']
    assert shots[0]['kind']=='face' and shots[0]['subjects']==['amira'] and shots[0]['duration']<=.00101
    assert any(r['kind']=='wide' for r in shots)
    t=shots[0]['start']+.01
    trace=probe_composition(comps[0],[t,0,t],chrome=s.chrome(),framing=True)
    boxes=[trace['samples'][i]['framing'][0]['regions']['face'] for i in (0,2)]
    assert all(abs(a-b)<.05 for a,b in zip(*boxes)), 'native cut depends on seek direction'
    x,y,w,h=boxes[0]
    assert x>=0 and y>=0 and x+w<=ctx['canvas'][0] and y+h<=ctx['canvas'][1]
    assert not list(s.cache_dir.glob('renders/*.mp4')) and not (tmp/'film').exists()
