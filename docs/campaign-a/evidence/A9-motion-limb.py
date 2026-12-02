"""A9 / NEW-A8-05: motion check with whole-body vs limb-level measurement on labelled kept films (read-only).

usage: python A9-motion-limb.py <out.json> pos:<label>=<generation-dir> ... neg:<label>=<generation-dir> ...

For every film, verify it twice: avvisual.MOTION_REGION = "body" (the A4-A8 measurement: rendered change on the whole
rig box) and "limb" (A9: the larger of body change and the change on the box of a limb whose own pose channels moved
>= POSE_EPS). Positives are correctly animated films (every moving rig must PASS); negatives are the A4 `frozen` /
`frozen_pan` controls (every rig that moves in the composition must FAIL). Prints the per-character verdicts, the
flips between the two measurements, and per statistic the positive minimum and negative maximum (separation).
Writes only <out.json>. Nothing is rendered; the probe and FFmpeg decode run as in `aether verify`.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from aethercartoon import avvisual  # noqa: E402
from aethercartoon.verify import verify_film  # noqa: E402


def main(out: Path, specs: list[str]) -> int:
    rows: dict[str, dict] = {}
    films: dict[str, dict] = {}
    labels = [s.partition("=")[0] for s in specs]
    assert len(set(labels)) == len(labels), f"duplicate labels: {sorted(x for x in labels if labels.count(x) > 1)}"
    for spec in specs:
        label, _, d = spec.partition("=")
        kind = label.split(":", 1)[0]
        assert kind in ("pos", "neg"), spec
        for region in ("body", "limb"):
            avvisual.MOTION_REGION = region
            t0 = time.time()
            rep = verify_film(Path(d), sheet=False, write=False)
            m = rep["checks"]["motion"]
            films.setdefault(label, {"dir": d})[region] = {"motion": m["status"], "film": rep["status"],
                                                             "failed": sorted(k for k, v in rep["checks"].items() if v["status"] == "FAIL"),
                                                             "seconds": round(time.time() - t0, 1)}
            for sc in m.get("scenes", []):
                for ch in sc.get("characters", []):
                    r = rows.setdefault(f"{label}|{sc['scene']}|{ch['host']}", {"kind": kind})
                    r[region] = {"status": ch["status"], "peak": ch.get("rendered_peak"), "mean": ch.get("rendered_mean"), "rho": ch.get("rho"),
                                 "limb_pairs": sum(1 for p in ch.get("pairs", []) if p.get("limbs"))}
            print(f"{label} {region}: motion {m['status']} film {rep['status']}", flush=True)
        out.write_text(json.dumps({"films": films, "characters": rows}, indent=1), encoding="utf-8")

    def judged(kind, region):
        return [r[region] for r in rows.values() if r["kind"] == kind and region in r and r[region]["status"] in ("PASS", "FAIL")]

    summary = {}
    for region in ("body", "limb"):
        pos, neg = judged("pos", region), judged("neg", region)
        summary[region] = {
            "positives": len(pos), "positives_pass": sum(r["status"] == "PASS" for r in pos),
            "negatives": len(neg), "negatives_fail": sum(r["status"] == "FAIL" for r in neg),
            "pos_min_peak": min((r["peak"] for r in pos), default=None), "neg_max_peak": max((r["peak"] for r in neg), default=None),
            "pos_min_mean": min((r["mean"] for r in pos), default=None), "neg_max_mean": max((r["mean"] for r in neg), default=None),
            "neg_max_rho": max((r["rho"] for r in neg if r["rho"] is not None), default=None),
        }
    flips = {k: (v["body"]["status"], v["limb"]["status"]) for k, v in rows.items()
             if "body" in v and "limb" in v and v["body"]["status"] != v["limb"]["status"]}
    result = {"films": films, "characters": rows, "summary": summary, "flips": flips,
              "thresholds": {"peak_min": avvisual.MOTION_PEAK_MIN, "mean_min": avvisual.MOTION_MEAN_MIN, "rho_min": avvisual.MOTION_RHO_MIN,
                             "pose_eps": avvisual.POSE_EPS}}
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({"summary": summary, "flips": flips}, indent=1))
    bad_pos = [k for k, v in rows.items() if v["kind"] == "pos" and v.get("limb", {}).get("status") == "FAIL"]
    bad_neg = [k for k, v in rows.items() if v["kind"] == "neg" and v.get("limb", {}).get("status") == "PASS"]
    print("limb: positives FAIL", bad_pos, "negatives PASS", bad_neg)
    return 1 if bad_pos or bad_neg else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
