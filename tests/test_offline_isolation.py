"""A6 / G6: enforced offline production (AC-10).

Linux (the qualified platform): an OS boundary, a fresh network namespace with only loopback (scripts/ci/netns-run.sh).
  1. positive control: the intentional probe (scripts/ci/net_probe.py: DNS, TCP, UDP DNS query, HTTPS from Python and
     from Node fetch) REACHES the network outside the boundary; otherwise the probe would prove nothing.
  2. the same probe inside the boundary: every external attempt is blocked (not merely timed out); loopback works.
  3. a real two-scene film from COLD caches (speech, compile, render, HyperFrames cache) is produced with --offline
     inside the boundary and passes verify; a WARM offline rerun inside it reuses every stage and gives the same film.
  4. an online cold reference of the same screenplay: speech WAVs and compiled compositions are byte-identical and the
     final film matches within the declared tolerances (audio PCM identical; video PSNR >= 40 dB min / 45 dB mean).
Windows: no OS boundary is applied (that would need the owner's VM / adapter / firewall decision). The film is produced
with --offline while the process tree's TCP connections and UDP endpoints are sampled; that is MONITORING, recorded as
such, and does not qualify Windows offline enforcement.

Opt-in like tests/test_integration.py; AETHER_REQUIRE_E2E=1 turns missing prerequisites into failures.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from aethercartoon import publish, renderer, screenplay
from aethercartoon.config import Settings
from aethercartoon.util import sha256_file
from aethercartoon.verify import verify_film

ROOT = Path(__file__).resolve().parent.parent
FILM = ROOT / "tests" / "fixtures" / "a4" / "acceptance.screenplay.json"
PROBE = ROOT / "scripts" / "ci" / "net_probe.py"
NETNS = ROOT / "scripts" / "ci" / "netns-run.sh"
REQUIRED = os.environ.get("AETHER_REQUIRE_E2E") == "1"
ENABLED = REQUIRED or os.environ.get("AETHER_INTEGRATION") == "1"
pytestmark = pytest.mark.skipif(not ENABLED, reason="set AETHER_INTEGRATION=1 to run (AETHER_REQUIRE_E2E=1 makes it mandatory)")
PSNR_MIN_DB, PSNR_MEAN_DB = 40.0, 45.0


def _need(cond: bool, what: str):
    if not cond:
        (pytest.fail if REQUIRED else pytest.skip)(f"isolation prerequisite missing: {what}")


def _evidence(name: str, data) -> None:
    d = os.environ.get("AETHER_E2E_ARTIFACTS")
    if d:
        Path(d).mkdir(parents=True, exist_ok=True)
        (Path(d) / name).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _env(tmp: Path, tag: str) -> dict:
    return dict(os.environ, AETHER_CACHE=str(tmp / tag / "cache"), AETHER_BUILD=str(tmp / tag / "build"),
                AETHER_OUTPUT=str(tmp / tag / "out"), PYTHONUTF8="1")


def _produce(tmp: Path, tag: str, *, offline: bool, wrap: list) -> tuple[Path, dict, str]:
    out = tmp / tag / "out" / "film"
    cmd = [*wrap, sys.executable, "-m", "aethercartoon", "produce", str(FILM), "--out", str(out)] + (["--offline"] if offline else [])
    p = subprocess.run(cmd, cwd=ROOT, env=_env(tmp, tag), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=2400)
    log = p.stdout + p.stderr
    assert p.returncode == 0, f"{tag} produce failed (exit {p.returncode}):\n{log[-4000:]}"
    return out, json.loads((publish.resolve(out) / "manifest.json").read_text(encoding="utf-8")), log


def _probe(wrap: list) -> dict:
    p = subprocess.run([*wrap, sys.executable, str(PROBE), "--node"], cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(p.stdout.strip().splitlines()[-1])


def _psnr(a: Path, b: Path) -> dict:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(a), "-i", str(b), "-lavfi", "[0:v][1:v]psnr", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"PSNR .*average:(\S+) min:(\S+) max:(\S+)", p.stderr)
    assert m, p.stderr[-1500:]
    val = lambda s: float("inf") if s == "inf" else float(s)  # noqa: E731
    return {"average_db": val(m.group(1)), "min_db": val(m.group(2)), "max_db": val(m.group(3))}


def _pcm(path: Path) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-"],
                          capture_output=True, check=True).stdout


def _film(out: Path, mf: dict) -> Path:
    return publish.resolve(out) / mf["output"]["path"]


def _composition_digests(tmp: Path, tag: str) -> dict:
    comps = tmp / tag / "build" / "compositions"
    return {d.name: {f.relative_to(d).as_posix(): sha256_file(f) for f in sorted(d.rglob("*")) if f.is_file()}
            for d in sorted(comps.iterdir()) if d.is_dir()}


def _speech_digests(tmp: Path, tag: str) -> dict:
    return {f.name: sha256_file(f) for f in sorted((tmp / tag / "cache" / "speech").glob("*.wav"))}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux network-namespace boundary")
def test_linux_offline_production_under_enforced_isolation(tmp_path):
    s = Settings()
    _need(shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"]).returncode == 0, "passwordless sudo (to create the namespace)")
    for tool in ("unshare", "setpriv", "ip", "ffmpeg", "node"):
        _need(shutil.which(tool) is not None, tool)
    _need(renderer.identity(s, full=False)["ok"], "provisioned HyperFrames runtime (aether install-renderer)")
    wrap = ["bash", str(NETNS)]

    outside = _probe([])
    inside = _probe(wrap)
    _evidence("a6-probe.json", {"outside": outside, "inside": inside})
    assert outside["_summary"]["any_external_reached"], f"positive control could not reach the network; isolation unverifiable: {outside}"
    external = {k: v for k, v in inside.items() if not k.startswith("_") and k != "loopback"}
    assert all(v == "blocked" for v in external.values()), f"inside the boundary something was not blocked: {external}"
    assert inside["loopback"] == "reached", "the renderer needs loopback inside the boundary"

    off_out, off, off_log = _produce(tmp_path, "offline", offline=True, wrap=wrap)
    assert off["release_qualified"] is True and off["provenance"]["renderer"]["ok"]
    stats = off["speech_stats"]
    assert stats["synthesized"] > 0 and stats["reused"] == 0, "not a cold run"
    assert all(not any(sc["reused"].values()) for sc in off["scenes"]), "a stage was reused: not a cold run"
    report = verify_film(off_out, screenplay.load(FILM, s).library)
    assert report["pass"], {k: v for k, v in report["checks"].items() if not v["pass"]}

    # Warm offline run in the same roots, still inside the boundary: every stage reused, same film.
    _, warm, _ = _produce(tmp_path, "offline", offline=True, wrap=wrap)
    assert warm["speech_stats"]["synthesized"] == 0 and warm["speech_stats"]["reused"] == stats["synthesized"], warm["speech_stats"]
    assert all(all(sc["reused"].values()) for sc in warm["scenes"]), "warm offline run rebuilt a stage"
    assert warm["output"]["sha256"] == off["output"]["sha256"], "warm offline film differs from the cold one"
    assert warm["release_qualified"] is True

    ref_out, ref, _ = _produce(tmp_path, "online", offline=False, wrap=[])
    speech_off, speech_ref = _speech_digests(tmp_path, "offline"), _speech_digests(tmp_path, "online")
    comps_off, comps_ref = _composition_digests(tmp_path, "offline"), _composition_digests(tmp_path, "online")
    film_off, film_ref = _film(off_out, off), _film(ref_out, ref)
    psnr = _psnr(film_off, film_ref)
    pcm_equal = _pcm(film_off) == _pcm(film_ref)
    result = {"film": FILM.name, "speech_files": len(speech_off), "speech_identical": speech_off == speech_ref,
              "compositions": len(comps_off), "compositions_identical": comps_off == comps_ref,
              "film_bytes_identical": sha256_file(film_off) == sha256_file(film_ref), "audio_pcm_identical": pcm_equal,
              "video_psnr": psnr, "tolerance": {"psnr_min_db": PSNR_MIN_DB, "psnr_mean_db": PSNR_MEAN_DB},
              "offline_verify": report["pass"], "offline_problems": off["provenance"]["problems"]}
    _evidence("a6-offline-vs-online.json", result)
    assert result["speech_identical"], "offline speech differs from the online reference"
    assert result["compositions_identical"], "offline compositions differ from the online reference"
    assert pcm_equal, "film audio differs between offline and online runs"
    assert psnr["min_db"] >= PSNR_MIN_DB and psnr["average_db"] >= PSNR_MEAN_DB, f"video outside tolerance: {psnr}"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows monitoring (no OS boundary)")
def test_windows_offline_production_monitored(tmp_path):
    """MONITORING ONLY: Windows offline enforcement stays UNVERIFIED (docs/OFFLINE.md)."""
    s = Settings()
    _need(renderer.identity(s, full=False)["ok"], "provisioned HyperFrames runtime (aether install-renderer)")
    report = tmp_path / "monitor.json"
    env = _env(tmp_path, "offline")
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "offline_probe.ps1"),
                        "-Screenplay", str(FILM), "-Report", str(report), "-OutDir", str(tmp_path / "offline" / "out" / "film")],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=2400)
    data = json.loads(report.read_text(encoding="utf-8-sig")) if report.is_file() else {}
    _evidence("a6-windows-monitor.json", {**data, "boundary": "none (monitoring only)", "exit": p.returncode})
    assert p.returncode == 0, (p.stdout + p.stderr)[-4000:]
    assert data["loopback_only"], f"non-loopback TCP observed during an offline production: {data['external']}"
    assert not data["udp_nonlocal"], f"non-loopback UDP endpoints during an offline production: {data['udp_nonlocal']}"
