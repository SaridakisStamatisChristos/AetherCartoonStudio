"""A4 threshold calibration and negative-control run over REAL produced generations.

usage: python A4-calibrate.py <scratch> <label>=<generation-dir> [...]   (label prefix 'cal:' or 'hold:')
       e.g. cal:hello=out/hello  hold:a-day-out=out/a-day-out

For every generation: verify it (must PASS), then build each negative control from tests/a4_mutants.py (plus the
wrong-voice recording and, for single-scene films, the mouth-disconnected re-render) and verify it (the intended
checks must FAIL). Prints a JSON summary with the per-line / per-pair metric distributions of positives and
negatives so thresholds can be checked for separation. Writes only under <scratch>.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import a4_mutants as M  # noqa: E402

from aethercartoon.config import Settings  # noqa: E402
from aethercartoon.publish import resolve  # noqa: E402
from aethercartoon.verify import verify_film  # noqa: E402


def metrics(rep: dict) -> dict:
    c = rep["checks"]
    out = {"status": rep["status"], "failed": sorted(k for k, v in c.items() if v["status"] == "FAIL"),
           "unverified": sorted(k for k, v in c.items() if v["status"] == "UNVERIFIED")}
    out["ncc"] = [x.get("ncc") for x in c.get("dialogue", {}).get("lines", [])]
    out["lag_ms"] = [x.get("lag_ms") for x in c.get("dialogue", {}).get("lines", [])]
    out["resid_dbfs"] = c.get("audio_mix", {}).get("worst_residual_dbfs")
    out["mouth"] = [(x.get("r"), x.get("contrast"), x["status"]) for x in c.get("mouth", {}).get("lines", [])]
    out["cue_cov"] = [x.get("voiced_open_coverage") for x in c.get("cues", {}).get("lines", [])]
    out["motion"] = [(ch.get("host"), ch.get("rendered_median"), ch["status"]) for s in c.get("motion", {}).get("scenes", []) for ch in s.get("characters", [])]
    return out


def main():
    scratch = Path(sys.argv[1])
    scratch.mkdir(parents=True, exist_ok=True)
    s = Settings(cache_dir=scratch / "cal-cache", build_dir=scratch / "cal-build", output_dir=scratch / "cal-out")
    summary = {"positives": {}, "negatives": {}, "unexpected": []}
    for arg in sys.argv[2:]:
        label, path = arg.split("=", 1)
        gen = resolve(Path(path))
        t = time.perf_counter()
        pos = verify_film(gen, sheet=False, write=False)
        summary["positives"][label] = {**metrics(pos), "seconds": round(time.perf_counter() - t, 1)}
        if pos["status"] != "PASS":
            summary["unexpected"].append(f"{label}: positive is {pos['status']}")
        names = list(M.MUTANTS)
        has_lines = bool(M._lines(gen))
        needs_lines = {"tone_gated", "muted", "shifted", "swapped", "wrong_recording", "srt_end_later", "srt_missing_entry",
                       "srt_text_changed", "srt_invalid_stamp", "stale_cue_file", "cues_delayed", "wrong_actor"}
        for name in names + ["wrong_recording", "disconnected_mouth"]:
            if name in needs_lines and not has_lines:
                continue                       # not applicable: the film has no spoken line to mutate
            if name.startswith("sfx_") and not M.has_sfx(gen):
                continue                       # A8: not applicable: the film has no sound effect to mutate
            work = scratch / "mut" / label.replace(":", "-") / name
            try:
                if name == "wrong_recording":
                    d = M.make(gen, work, name, M.other_voice_recording(gen, s))
                elif name == "disconnected_mouth":
                    import json as _j
                    if len(_j.loads((gen / "manifest.json").read_text(encoding="utf-8"))["scenes"]) != 1:
                        continue
                    work.mkdir(parents=True, exist_ok=True)
                    film = M.disconnected_mouth_film(gen, work.parent / "dm-render", s)
                    d = M.make(gen, work, "video_from", film)
                else:
                    if name in ("swapped",) and sum(1 for _ in M._lines(gen)) < 2:
                        continue
                    if name.startswith("srt_") and not (gen / "film.srt").is_file():
                        continue
                    if name in ("stale_cue_file", "cues_delayed", "rig_changed", "wrong_actor", "swapped", "shifted", "muted") and not M._lines(gen):
                        continue
                    d = M.make(gen, work, name)
                rep = verify_film(d, sheet=False, write=False)
            except Exception as exc:  # noqa: BLE001 - recorded, never hidden
                summary["unexpected"].append(f"{label}/{name}: {type(exc).__name__}: {exc}"[:300])
                continue
            m = metrics(rep)
            want = M.EXPECT_FAIL.get(name, set())
            if not has_lines:
                want = want - {"mouth", "dialogue", "cues"}     # those checks are NOT_APPLICABLE without dialogue
            missed = sorted(want - set(m["failed"]))
            summary["negatives"][f"{label}/{name}"] = {**m, "expected_fail": sorted(want), "missed": missed}
            if rep["status"] == "PASS" or missed:
                summary["unexpected"].append(f"{label}/{name}: status {rep['status']}, intended checks not failing: {missed}")
            (scratch / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")   # A8: kept if stopped
        (scratch / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
