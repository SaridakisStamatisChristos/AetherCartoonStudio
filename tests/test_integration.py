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
from pathlib import Path

import pytest

from aethercartoon import screenplay
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer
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
    render_log = (out / "logs" / "hello.render.log").read_text(encoding="utf-8")
    assert f"hyperframes@{s.hyperframes_version}" in render_log and " render " in render_log, "HyperFrames was not invoked"
    assert len(list((tmp / "cache" / "renders").glob("*.mp4"))) == 1
    assert len(list((tmp / "cache" / "speech").glob("*.wav"))) == 2

    report = verify_film(out, screenplay.load(HELLO, s).library)
    failed = {k: v for k, v in report["checks"].items() if not v["pass"]}
    assert report["pass"], failed
    assert report["checks"]["format"]["width"] == 1280 and report["checks"]["format"]["fps"] == 24
    assert len(cold["output"]["lines"]) == 2

    log_size = len(render_log)
    warm = Producer(s).produce(screenplay.load(HELLO, s), out)
    assert warm["speech_stats"]["synthesized"] == 0 and warm["speech_stats"]["reused"] == 2
    assert warm["scenes"][0]["reused"] == {"compile": True, "render": True, "normalize": True}
    assert len((out / "logs" / "hello.render.log").read_text(encoding="utf-8")) == log_size, "warm run invoked the renderer"
    assert verify_film(out, screenplay.load(HELLO, s).library)["pass"]

    dest = os.environ.get("AETHER_E2E_ARTIFACTS")
    if dest:                                    # CI evidence: small reports only (no media)
        Path(dest).mkdir(parents=True, exist_ok=True)
        for name in ("manifest.json", "verify.json", "film.srt"):
            shutil.copy(out / name, Path(dest) / name)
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
