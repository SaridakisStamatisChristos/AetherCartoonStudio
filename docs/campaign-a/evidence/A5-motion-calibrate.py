"""A5 / NEW-A5-02: motion-oracle statistics on labelled positives and negatives.

usage: python A5-motion-calibrate.py <scratch> <label>=<generation-dir> ...

Positives: every rig the composition moves in each given (real, freshly produced) generation. Negatives: the same rigs
in the A4 negative controls `frozen` (one frame held for the whole film) and `frozen_pan` (one frame held with a slow pan,
so only the camera moves), built by tests/a4_mutants.py. For each (rig, scene) the per-pair data (DOM pose change,
rendered body change) come from verify's motion check. Prints, per candidate statistic, the positive minimum and the
negative maximum, so a threshold can be checked for separation. Writes only under <scratch>.

Candidates:
  a4_peak / a4_mean     the A4 rule (max / mean rendered change over pairs with pose change >= POSE_EPS)
  rho                   Spearman rank correlation of rendered change with pose change over all sampled pairs
  contrast              median rendered change of moved pairs (pose >= POSE_EPS) - median of still pairs (pose < 3)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import numpy as np  # noqa: E402

import a4_mutants as M  # noqa: E402
from aethercartoon import avvisual  # noqa: E402
from aethercartoon.publish import resolve  # noqa: E402
from aethercartoon.verify import verify_film  # noqa: E402


def rows(rep: dict, film: str, kind: str) -> list[dict]:
    out = []
    for s in rep["checks"]["motion"].get("scenes", []):
        for ch in s.get("characters", []):
            pairs = ch.get("pairs")
            if not pairs:
                continue
            st = avvisual.motion_stats(pairs)
            out.append({"film": film, "kind": kind, "scene": s["scene"], "host": ch["host"], "status": ch["status"], **st})
    return out


def main() -> int:
    scratch = Path(sys.argv[1]).resolve()
    data = []
    for spec in sys.argv[2:]:
        label, path = spec.split("=", 1)
        gen = resolve(Path(path))
        data += rows(verify_film(gen, sheet=False, write=False), label, "positive")
        for neg in ("frozen", "frozen_pan"):
            d = M.make(gen, scratch / "mut" / f"{label}-{neg}", neg)
            data += rows(verify_film(d, sheet=False, write=False), label, neg)
    summary = {}
    for stat in ("a4_peak", "a4_mean", "rho", "contrast"):
        pos = [r[stat] for r in data if r["kind"] == "positive" and r[stat] is not None]
        neg = [r[stat] for r in data if r["kind"] != "positive" and r[stat] is not None]
        summary[stat] = {"positive_min": min(pos) if pos else None, "negative_max": max(neg) if neg else None,
                         "n_pos": len(pos), "n_neg": len(neg)}
    (scratch / "A5-motion.json").write_text(json.dumps({"summary": summary, "rows": data}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for r in sorted(data, key=lambda r: (r["kind"], r["rho"] if r["rho"] is not None else -9)):
        print(f"{r['kind']:<10} {r['film']:<14} {r['scene']:<8} {r['host']:<8} {r['status']:<6} rho {r['rho']}  contrast {r['contrast']}  "
              f"a4 {r['a4_peak']}/{r['a4_mean']}  moved {r['moved']} still {r['still']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
