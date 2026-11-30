"""A7 / AC-14: the windowed audio check against the A6 full-array formulation, on real generations.

    python docs/campaign-a/evidence/A7-ac14-equivalence.py GEN_DIR [GEN_DIR ...] [--ref c5820ff] [--json OUT]

Reference: aethercartoon/avaudio.py at --ref (the A6 merge, loaded from git: independent of the working tree), run on
fully decoded arrays exactly as A6 verify_film did. Candidate: avaudio.check_film_audio (the working tree). Reported
per generation: statuses, per-line metrics that must be identical (ncc, lag_ms, rms_dbfs, gain_db, problems), and the
numeric deltas of film gain, worst residual, worst margin and minimum dialogue SNR, plus each side's traced peak memory.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from aethercartoon import avaudio, expect  # noqa: E402
from aethercartoon.publish import resolve  # noqa: E402
from aethercartoon.util import read_json  # noqa: E402


def load_ref(rev: str):
    src = subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:aethercartoon/avaudio.py"], capture_output=True, text=True, check=True).stdout
    spec = importlib.util.spec_from_loader("avaudio_ref", loader=None)
    mod = importlib.util.module_from_spec(spec)
    exec(compile(src, f"{rev}:avaudio.py", "exec"), mod.__dict__)
    return mod


def traced(fn):
    tracemalloc.start()
    try:
        out = fn()
        return out, round(tracemalloc.get_traced_memory()[1] / 2**20, 1)
    finally:
        tracemalloc.stop()


def compare(gen: Path, ref) -> dict:
    gen = resolve(gen)
    mf = read_json(gen / "manifest.json")
    exp = expect.build(gen, mf)
    film = gen / mf["output"]["path"]

    def old():
        clips = {ln.clip_src: ref.decode(ln.wav) for ln in exp.lines if ln.wav is not None}
        return ref.check_dialogue(exp, ref.decode(film), clips)

    (od, om), old_mb = traced(old)
    (nd, nm), new_mb = traced(lambda: avaudio.check_film_audio(exp, film))
    keys = ("status", "ncc", "lag_ms", "rms_dbfs", "gain_db", "problems")
    line_diffs = [{"line": i, "old": {k: a.get(k) for k in keys}, "new": {k: b.get(k) for k in keys}}
                  for i, (a, b) in enumerate(zip(od.get("lines", []), nd.get("lines", []))) if any(a.get(k) != b.get(k) for k in keys)]
    d = lambda k, a, b: None if a.get(k) is None or b.get(k) is None else round(b[k] - a[k], 4)
    return {"generation": str(gen), "duration_s": round(exp.duration, 3), "lines": len(exp.lines),
            "dialogue": [od["status"], nd["status"]], "audio_mix": [om["status"], nm["status"]],
            "line_count": [len(od.get("lines", [])), len(nd.get("lines", []))], "line_diffs": line_diffs[:10], "n_line_diffs": len(line_diffs),
            "film_gain_db": [od.get("film_dialogue_gain_db"), nd.get("film_dialogue_gain_db")],
            "worst_residual_dbfs": [om.get("worst_residual_dbfs"), nm.get("worst_residual_dbfs")],
            "worst_margin_db": [om.get("worst_margin_db"), nm.get("worst_margin_db")], "d_worst_margin_db": d("worst_margin_db", om, nm),
            "min_dialogue_snr_db": [om.get("min_dialogue_snr_db"), nm.get("min_dialogue_snr_db")],
            "windows_over": [len(om.get("windows_over", [])), len(nm.get("windows_over", []))],
            "mix_problems_equal": om.get("problems") == nm.get("problems"),
            "traced_peak_mb": {"a6_full_array": old_mb, "a7_windowed": new_mb}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gens", nargs="+", type=Path)
    ap.add_argument("--ref", default="c5820ff")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--mutants", type=Path, help="also compare A4 audio negative controls of the first generation, built here")
    a = ap.parse_args()
    ref = load_ref(a.ref)
    if a.mutants:
        sys.path.insert(0, str(ROOT / "tests"))
        import a4_mutants

        base = resolve(a.gens[0])
        for name in ("tone_gated", "tone_added", "muted", "shifted", "swapped", "truncated"):
            a.gens.append(a4_mutants.make(base, a.mutants / name, name))
    rows = []
    for g in a.gens:
        try:
            r = compare(g, ref)
        except Exception as e:                       # report, do not hide
            r = {"generation": str(g), "error": f"{type(e).__name__}: {e}"}
        rows.append(r)
        print(json.dumps(r), flush=True)
    if a.json:
        a.json.write_text(json.dumps({"ref": a.ref, "rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
