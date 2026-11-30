"""A5 reproducer: lip-sync backend selection, recording and verification on the code under test.

    .venv/Scripts/python.exe docs/campaign-a/evidence/A5-repro.py --rhubarb PATH/TO/rhubarb[.exe] [--out DIR]

Run it on the A4 code (before the A5 change) to observe the defects, and again after it to observe the repair. Uses
isolated cache/build/output roots under --out (default: a temp folder). Needs the real toolchain (Kokoro, character
compiler, Chrome, HyperFrames, FFmpeg) and a Rhubarb executable. Prints one JSON object; writes nothing in the repo.

  R1  can a backend be requested?          `produce --lipsync rhubarb` and `output.lipsync` in a screenplay
  R2  does Rhubarb on the environment switch the backend, and is that recorded in the manifest?
  R3  does the verifier check the cues' backend label against the production record?
  R4  does a film made with Rhubarb cues pass the A4 verifier?
  R5  is a requested-but-missing Rhubarb a clear failure?
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from aethercartoon import screenplay  # noqa: E402
from aethercartoon.config import AetherError, Settings  # noqa: E402
from aethercartoon.pipeline import Producer  # noqa: E402
from aethercartoon.verify import verify_film  # noqa: E402

HELLO = ROOT / "examples" / "films" / "hello.screenplay.json"


def _settings(root: Path) -> Settings:
    return Settings(cache_dir=root / "cache", build_dir=root / "build", output_dir=root / "out")


def _cli(work: Path, *args, env=None) -> tuple[int, str]:
    env = dict(env or os.environ)
    env.update(AETHER_CACHE=str(work / "cli" / "cache"), AETHER_BUILD=str(work / "cli" / "build"), AETHER_OUTPUT=str(work / "cli" / "out"))
    p = subprocess.run([sys.executable, "-m", "aethercartoon", *map(str, args)], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout + p.stderr).strip().splitlines()[-1:] and (p.stdout + p.stderr).strip().splitlines()[-1]


def _methods(gen_or_build: Path) -> list:
    out = []
    for f in sorted(gen_or_build.rglob("*.cues.js")):
        m = re.search(r"=\s*(\{.*\})\s*;?\s*$", f.read_text(encoding="utf-8"), re.S)
        out.append(json.loads(m.group(1))["metadata"].get("method"))
    return out


def _lipsync_record(mf: dict) -> dict:
    return {"manifest.lipsync": mf.get("lipsync"), "provenance.rhubarb": (mf.get("provenance") or {}).get("rhubarb")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rhubarb", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    work = Path(a.out or tempfile.mkdtemp(prefix="a5-repro-")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    rh = Path(a.rhubarb).resolve()
    res: dict = {"head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()}

    # R1 ------------------------------------------------------------------------------------------------------
    code, last = _cli(work, "produce", HELLO, "--lipsync", "rhubarb", "--dry-run", "--out", work / "r1-out")
    sp = json.loads(HELLO.read_text(encoding="utf-8"))
    sp.setdefault("output", {})["lipsync"] = "spectral"
    (work / "r1.screenplay.json").write_text(json.dumps(sp), encoding="utf-8")
    try:
        screenplay.load(work / "r1.screenplay.json", _settings(work / "r1"))
        field = "accepted"
    except AetherError as exc:
        field = f"rejected: {str(exc)[:160]}"
    res["R1"] = {"cli --lipsync rhubarb": {"exit": code, "last_line": last}, "screenplay output.lipsync": field}

    # R2 + R4: full productions without and with RHUBARB in the environment ----------------------------------
    # "no_rhubarb" hides every Rhubarb (RHUBARB, PATH entries holding one, and an `aether install-rhubarb` copy).
    saved = {k: os.environ.get(k) for k in ("RHUBARB", "PATH", "AETHER_RHUBARB_DIR")}
    no_rh_path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep) if not (Path(p) / rh.name).is_file())
    runs = {}
    try:
        for label, env_rh in (("no_rhubarb", None), ("rhubarb_in_env", str(rh))):
            os.environ.pop("RHUBARB", None)
            if env_rh:
                os.environ["RHUBARB"] = env_rh
            else:
                os.environ["PATH"] = no_rh_path
                os.environ["AETHER_RHUBARB_DIR"] = str(work / "no-rhubarb-installed")
            s = _settings(work / label)
            try:
                m = Producer(s).produce(screenplay.load(HELLO, s), work / label / "out" / "hello")
            except AetherError as exc:
                text = str(exc)
                runs[label] = {"state": "production failed", "status": None, "failed": None, "cue_methods": None, "compile_keys": None,
                               "cue_problems": [text.splitlines()[0][:200], *[ln[:200] for ln in text.splitlines() if "Could not open" in ln][:1]],
                               "mouth_r": None, "manifest.lipsync": None, "provenance.rhubarb": None, "gen": None}
                continue
            gen = Path(m["published"]["dir"])
            cues = m["verification"]["checks"]["cues"]
            runs[label] = {"state": m["published"]["state"], "status": m["verification"]["status"],
                           "failed": sorted(k for k, v in m["verification"]["checks"].items() if v["status"] == "FAIL"),
                           "cue_methods": _methods(gen), "compile_keys": [sc["compile_key"][:12] for sc in m["scenes"]],
                           "cue_problems": [p for ln in cues.get("lines", []) for p in ln.get("problems", [])][:6],
                           "mouth_r": [ln.get("r") for ln in m["verification"]["checks"]["mouth"].get("lines", [])],
                           **_lipsync_record(m), "gen": gen}
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    res["R2"] = {k: {x: v[x] for x in ("cue_methods", "compile_keys", "manifest.lipsync", "provenance.rhubarb")} for k, v in runs.items()}
    res["R4"] = {k: {x: v[x] for x in ("state", "status", "failed", "cue_problems", "mouth_r")} for k, v in runs.items()}

    # R3: relabel the cue backend of a verified generation (spectral cues claiming to be Rhubarb) -------------
    src = runs["no_rhubarb"]["gen"]
    if src is None:
        raise SystemExit("the spectral production failed; cannot run R3")
    dst = work / "r3-relabelled"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    for f in ("verify.json", "continuity.png"):
        (dst / f).unlink(missing_ok=True)
    for f in dst.rglob("*.cues.js"):
        f.write_text(f.read_text(encoding="utf-8").replace('"method":"spectral"', '"method":"rhubarb"'), encoding="utf-8")
    rep = verify_film(dst, sheet=False, write=False)
    res["R3"] = {"relabelled_methods": _methods(dst), "verdict": rep["status"], "cues": rep["checks"]["cues"]["status"]}

    # R5: Rhubarb requested on a machine without it -----------------------------------------------------------
    env = dict(os.environ)
    env.pop("RHUBARB", None)
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if not (Path(p) / rh.name).is_file())
    env["AETHER_RHUBARB_DIR"] = str(work / "no-rhubarb-installed")
    code, last = _cli(work, "produce", HELLO, "--lipsync", "rhubarb", "--dry-run", "--out", work / "r5-out", env=env)
    res["R5"] = {"exit": code, "last_line": last}

    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
