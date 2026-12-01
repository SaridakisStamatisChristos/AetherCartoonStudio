"""A8 / NEW-A7-04: where do the closed-lip cues fit the audio? A second, different acoustic feature.

The verifier's cue rule (CUE_PHI) correlates voiced 10 ms frames with open shapes; on rhythmic sentences a shift by
about one syllable can fit nearly as well. This harness uses a different feature: a stop consonant (b, p) closes the
lips and the audio energy dips. Rhubarb's closed shape A should therefore sit on energy dips. For every A cue inside
the speech (not the first or last 80 ms of voicing), take the mean 10 ms RMS in dB relative to the line's median
voiced RMS ("dip depth"); scan the cue delay -0.5..+0.5 s; the delay with the deepest mean dip is where the A cues
fit. Validated before use: on positives (production cues of every dialogue clip of the kept generations) the deepest
dip must be at ~0, and on negatives (the same cues moved 0.3 s late / early) it must move by ~-+0.3 s.

usage: python A8-closure-lag.py OUT_JSON GEN_DIR [GEN_DIR ...] [who=text ...]
       who=text: synthesise with the generation's library voice (A8-kokoro-timing.Timed), Rhubarb cues as production.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
_spec = importlib.util.spec_from_file_location("kt", HERE / "A8-kokoro-timing.py")
kt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kt)

from aethercartoon import verify as V  # noqa: E402
from aethercartoon.avaudio import SR, decode  # noqa: E402
from aethercartoon.config import Settings  # noqa: E402

HOP = 0.01
EDGE = 0.08
SHIFT = 0.3


def rms_db(pcm) -> np.ndarray:
    n = int(SR * HOP)
    x = np.asarray(pcm, dtype=np.float64)[: len(pcm) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((x ** 2).mean(axis=1)) + 1e-9)


def dip_scan(pcm, cues: list) -> dict:
    db = rms_db(pcm)
    voiced = V._voiced_mask(pcm, SR, HOP)[: db.size]
    if not voiced.any():
        return {"a_cues": 0}
    ref = float(np.median(db[voiced]))
    first, last = np.argmax(voiced) * HOP + EDGE, (voiced.size - np.argmax(voiced[::-1])) * HOP - EDGE
    spans = [(c["start"], c["end"]) for c in cues if c["value"] == "A" and first <= c["start"] and c["end"] <= last]

    lo, hi = int(round(first / HOP)), int(round(last / HOP))

    def depth(delay: float):
        """Mean dip of the A cues moved by `delay`; None if any of them would leave the speech (silence is not a
        closure)."""
        vals = []
        for a, b in spans:
            i, j = int(round((a - delay) / HOP)), int(round((b - delay) / HOP))   # cue time = audio time + delay
            j = max(j, i + 1)
            if i < lo or j > hi:
                return None
            vals.append(float(db[i:j].mean()) - ref)
        return float(np.mean(vals)) if vals else None

    lags = np.round(np.arange(-0.5, 0.5001, 0.02), 2)
    scan = {float(s): depth(s) for s in lags}
    scan = {s: v for s, v in scan.items() if v is not None}
    if not spans or 0.0 not in scan:
        return {"a_cues": len(spans)}
    k = min(scan, key=lambda s: (scan[s], abs(s)))
    return {"a_cues": len(spans), "dip_at_0_db": round(scan[0.0], 2), "deepest_lag_s": k, "deepest_db": round(scan[k], 2),
            "lag_range_s": [min(scan), max(scan)]}


def shifted(cues: list, d: float) -> list:
    return [{**c, "start": max(0.0, c["start"] + d), "end": max(0.0, c["end"] + d)} for c in cues]


def main(argv):
    out = Path(argv[0])
    gens = [Path(a) for a in argv[1:] if "=" not in a]
    synth = [a.split("=", 1) for a in argv[1:] if "=" in a]
    rows, lib = [], {}
    for g in gens:
        lib.update(json.loads((g / "library.json").read_text(encoding="utf-8"))["characters"])
        for cjs in sorted(g.glob("scenes/*/*.cues.js")):
            doc = kt.load_js(cjs)
            pcm = decode(cjs.parent / doc["metadata"]["soundFile"])
            cues = doc["mouthCues"]
            env = kt.envelope(pcm, cues)
            rows.append({"film": g.name, "text": doc["metadata"]["text"], "envelope_pass": env["pass"], "envelope_far_lag_s": env["best_far_lag_s"],
                         "pos": dip_scan(pcm, cues), "late": dip_scan(pcm, shifted(cues, SHIFT)), "early": dip_scan(pcm, shifted(cues, -SHIFT))})
    if synth:
        S = Settings()
        timed = kt.Timed(S)
        with tempfile.TemporaryDirectory() as t:
            for i, (who, text) in enumerate(synth):
                c = lib[who]
                audio, sr, _ = timed(text, c["voice"], c.get("speed", 1.0), c.get("lang", "en-us"))
                wav = Path(t) / f"{who}-s{i}.wav"
                wav.write_bytes(kt.wav_bytes(audio, sr))
                cues = kt.rhubarb_cues(S, wav, text, Path(t))
                pcm = decode(wav)
                env = kt.envelope(pcm, cues)
                rows.append({"film": "synth", "text": text, "envelope_pass": env["pass"], "envelope_far_lag_s": env["best_far_lag_s"],
                             "envelope": env, "pos": dip_scan(pcm, cues), "late": dip_scan(pcm, shifted(cues, SHIFT)),
                             "early": dip_scan(pcm, shifted(cues, -SHIFT))})
    ok = [r for r in rows if "deepest_lag_s" in r["pos"]]
    lag = lambda k: sorted(r[k]["deepest_lag_s"] for r in ok if "deepest_lag_s" in r[k])
    summary = {"clips": len(rows), "with_inner_A_cues": len(ok), "pos_deepest_lags_s": lag("pos"),
               "late_deepest_lags_s": lag("late"), "early_deepest_lags_s": lag("early"),
               "synth": [{"text": r["text"], "envelope_pass": r["envelope_pass"], "envelope_far_lag_s": r["envelope_far_lag_s"], **r["pos"]}
                         for r in rows if r["film"] == "synth"]}
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
