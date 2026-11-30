"""Does giving Rhubarb the spoken text (--dialog) improve cue/audio agreement? Read-only use of upstream cues.py.

For every dialogue clip in a kept build (compositions/*/<who>-<hash>.wav with its .cues.js), regenerate cues with the
pinned Rhubarb through upstream tools/cues.py: (a) as production does (--text only), (b) with --dialog <text file>.
Score both with the verifier's own cue_audio_agreement and the A4 rule (phi >= CUE_PHI_MIN and no far lag fitting
better by > CUE_PHI_MARGIN). (a) must reproduce the production cues exactly (sanity check of the harness).

usage: python docs/campaign-a/evidence/A7-rhubarb-dialog.py BUILD_COMPOSITIONS_DIR OUT_JSON
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from aethercartoon import lipsync, verify as V  # noqa: E402
from aethercartoon.avaudio import SR, decode  # noqa: E402
from aethercartoon.config import Settings  # noqa: E402

S = Settings()
CUES_PY = S.char_root / "tools" / "cues.py"
RHUBARB = str(lipsync.locate(S)[0])


def load_js(p: Path) -> dict:
    t = p.read_text(encoding="utf-8")
    return json.loads(re.search(r"\] = (\{.*\});\s*$", t, re.S).group(1))


def gen(wav: Path, text: str, dialog: bool, tmp: Path) -> list:
    out = tmp / (wav.stem + (".d" if dialog else ".p") + ".json")
    cmd = [sys.executable, str(CUES_PY), str(wav), "--method", "rhubarb", "--text", text, "-o", str(out)]
    if dialog:
        d = tmp / (wav.stem + ".txt")
        d.write_text(text, encoding="utf-8")
        cmd += ["--dialog", str(d)]
    subprocess.run(cmd, check=True, capture_output=True, env={**os.environ, "RHUBARB": RHUBARB})
    return json.loads(out.read_text(encoding="utf-8"))["mouthCues"]


def score(pcm, mc) -> dict:
    a = V.cue_audio_agreement(pcm, SR, mc, neutral=V.CUE_NEUTRAL)
    ok = a["phi"] >= V.CUE_PHI_MIN and not (a["best_far_phi"] is not None and a["best_far_phi"] > a["phi"] + V.CUE_PHI_MARGIN)
    return {**a, "pass": ok}


def one(cjs: Path, tmp: Path) -> dict:
    doc = load_js(cjs)
    md = doc["metadata"]
    if md.get("method") != "rhubarb":
        return None
    wav = cjs.parent / md["soundFile"]
    pcm = decode(wav)
    plain, dlg = gen(wav, md["text"], False, tmp), gen(wav, md["text"], True, tmp)
    return {"scene_dir": cjs.parent.name[:12], "clip": md["soundFile"], "text": md["text"], "reproduces_production": plain == doc["mouthCues"],
            "production": score(pcm, doc["mouthCues"]), "dialog": score(pcm, dlg)}


if __name__ == "__main__":
    comps, out = Path(sys.argv[1]), Path(sys.argv[2])
    files = sorted(comps.glob("*/*.cues.js"))
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(6) as pool:
        rows = [r for r in pool.map(lambda f: one(f, Path(t)), files) if r]
    n = len(rows)
    summary = {"lines": n, "harness_reproduces_production": sum(r["reproduces_production"] for r in rows),
               "pass_production": sum(r["production"]["pass"] for r in rows), "pass_dialog": sum(r["dialog"]["pass"] for r in rows),
               "fixed_by_dialog": [r["text"] for r in rows if not r["production"]["pass"] and r["dialog"]["pass"]],
               "broken_by_dialog": [r["text"] for r in rows if r["production"]["pass"] and not r["dialog"]["pass"]],
               "mean_phi_production": round(sum(r["production"]["phi"] for r in rows) / n, 3),
               "mean_phi_dialog": round(sum(r["dialog"]["phi"] for r in rows) / n, 3)}
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    print(json.dumps(summary, indent=1))
