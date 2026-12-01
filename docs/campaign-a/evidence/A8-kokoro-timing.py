"""A8 / NEW-A7-04: an independent timing oracle for mouth cues, from the TTS model itself.

Kokoro (pinned kokoro-onnx 0.6.1, model kokoro-v1.0.onnx) generates speech from per-phoneme durations it predicts; the
library's create_timed() returns them as (phoneme, start, end). Production calls create(), which is create_timed()
without the timings. If create_timed() reproduces a produced clip SAMPLE FOR SAMPLE (checked for every clip; clips that
do not reproduce are reported and not scored), its phoneme timeline is the exact alignment of that audio: no aligner
model, no estimate. Independent of Rhubarb (which produced the cues) and of the verifier's RMS-envelope rule (CUE_PHI).

Per clip, against the cues actually used:
  * vowel phi(lag): Matthews phi of "a vowel is being spoken" vs "open cue shape" on 10 ms frames, cue delay
    -0.5..+0.5 s (lag > 0: cues late), closed-lip A left out as in the verifier (CUE_NEUTRAL). Reports phi at 0, the
    peak lag and the best phi beyond +-CUE_PEAK_LAG_S (the same decision structure as the verifier, different truth);
  * bilabial closure: share of p/b/m phoneme midpoints at which the cue shape is closed (A, or X rest) at lag 0, and
    the lag where that share peaks;
  * envelope rule: the verifier's own cue_audio_agreement on the same clip, for comparison.

Inputs: kept generation dirs (scenes/*/<who>_<hash>.cues.js + <who>-<hash>.wav, library.json for voice/speed/lang),
and optionally --synth WHO=TEXT (repeatable): synthesise TEXT with WHO's library voice, write a 16-bit WAV as
production does, make Rhubarb cues with upstream tools/cues.py exactly as the compiler does (--text only), then score.

usage: python A8-kokoro-timing.py OUT_JSON GEN_DIR [GEN_DIR ...] [--synth who=text ...]
Writes only OUT_JSON and a temporary directory. Needs >= 1 GB free RAM (checked).
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from aethercartoon import lipsync, verify as V  # noqa: E402
from aethercartoon.avaudio import SR, decode  # noqa: E402
from aethercartoon.config import Settings  # noqa: E402
from aethercartoon.tts import SpeechEngine  # noqa: E402

HOP = 0.01
VOWELS = set("aeiouyæɑɐɒəɚɛɜɝɪɔʊʌʏøœɨʉɯɤɘɵɞɶᵻᵊ") | set("AIOWYQ")    # IPA vowels + Kokoro's diphthong letters
BILABIALS = set("pbm")
CLOSED = {"A", "X"}


def free_gb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / 2**30
    except ImportError:
        return 99.0


def load_js(p: Path) -> dict:
    return json.loads(re.search(r"\] = (\{.*\});\s*$", p.read_text(encoding="utf-8"), re.S).group(1))


def wav_bytes(samples: np.ndarray, sr: int) -> bytes:
    b = io.BytesIO()
    sf.write(b, samples, sr, subtype="PCM_16", format="WAV")
    return b.getvalue()


def pcm16(path_or_bytes) -> np.ndarray:
    data, _ = sf.read(io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else str(path_or_bytes), dtype="int16")
    return data.reshape(-1)


class Timed:
    """create_timed() with the production engine's seeded session (same reset per synthesis as production)."""

    def __init__(self, settings: Settings):
        self.eng = SpeechEngine(settings)

    def __call__(self, text: str, voice: str, speed: float, lang: str):
        k = self.eng.kokoro()
        if not self.eng._fresh:
            k.sess = self.eng._seeded_session()
        self.eng._fresh = False
        audio, sr, timings = k.create_timed(text, voice=voice, speed=float(speed), lang=lang)
        return np.asarray(audio, dtype=np.float32).reshape(-1), sr, timings


def frames_mask(timings, n: int, pred) -> np.ndarray:
    m = np.zeros(n, dtype=bool)
    for t in timings:
        if pred(t.phoneme):
            a, b = int(round(t.start / HOP)), int(round(t.end / HOP))
            m[max(0, a):min(n, b)] = True
    return m


def score_vs_phonemes(timings, cues: list, length: float) -> dict:
    n = int(round(length / HOP))
    vowel = frames_mask(timings, n, lambda p: p in VOWELS)
    starts = np.array([c["start"] for c in cues]); ends = np.array([c["end"] for c in cues])
    is_open = np.array([c["value"] in V.OPEN for c in cues]); is_neutral = np.array([c["value"] in V.CUE_NEUTRAL for c in cues])
    shape = [c["value"] for c in cues]

    def at(t):
        k = int(np.searchsorted(starts, t, side="right") - 1)
        return k if 0 <= k < len(cues) and t < ends[k] else None

    def phi(delay):
        t = (np.arange(n) + 0.5) * HOP + delay
        k = np.searchsorted(starts, t, side="right") - 1
        ok = (k >= 0) & (t < ends[np.clip(k, 0, len(ends) - 1)])
        kk = np.clip(k, 0, len(cues) - 1)
        b = np.where(ok, is_open[kk], False)
        keep = ~(ok & is_neutral[kk])
        a, b = vowel[keep].astype(float), b[keep].astype(float)
        return 0.0 if a.size < 2 or a.std() == 0 or b.std() == 0 else float(np.corrcoef(a, b)[0, 1])

    lags = np.round(np.arange(-0.5, 0.5001, 0.02), 2)
    scan = np.array([phi(s) for s in lags])
    best = float(scan.max())
    k = min((i for i in range(lags.size) if scan[i] >= best - 1e-9), key=lambda i: abs(lags[i]))
    far = np.abs(lags) > V.CUE_PEAK_LAG_S + 1e-9
    mids = [(t.start + t.end) / 2 for t in timings if t.phoneme in BILABIALS]

    def closure(delay):
        hits = [at(m + delay) for m in mids]
        return float(np.mean([h is not None and shape[h] in CLOSED for h in hits])) if mids else None

    cl = {float(s): closure(s) for s in lags}
    cl_best = max(cl.values()) if mids else None
    cl_lag = min((s for s, v in cl.items() if v == cl_best), key=abs) if mids else None
    return {"vowel_phi": round(phi(0.0), 3), "vowel_peak_lag_s": float(lags[k]), "vowel_peak_phi": round(best, 3),
            "vowel_best_far_phi": round(float(scan[far].max()), 3), "vowel_best_far_lag_s": float(lags[far][int(np.argmax(scan[far]))]),
            "bilabials": len(mids), "bilabial_closed_at_0": None if cl_best is None else round(cl[0.0], 3),
            "bilabial_best": None if cl_best is None else round(cl_best, 3), "bilabial_best_lag_s": cl_lag}


def timeline_vs_audio(timings, pcm) -> dict:
    """Validity of the oracle itself, without the cues: does 'a phoneme is being spoken' (any token but pauses,
    punctuation and stress marks) line up with the clip's own voiced 10 ms frames? A usable timeline peaks at lag ~0."""
    voiced = V._voiced_mask(pcm, SR, HOP)
    n = voiced.size
    sp = frames_mask(timings, n + 60, lambda p: p.strip() != "" and p not in ".,!?;:ˈˌ—…\"'")

    def phi(lag_frames):
        idx = np.arange(n) + lag_frames
        ok = (idx >= 0) & (idx < sp.size)
        b = np.where(ok, sp[np.clip(idx, 0, sp.size - 1)], False).astype(float)
        a = voiced.astype(float)
        return 0.0 if a.std() == 0 or b.std() == 0 else float(np.corrcoef(a, b)[0, 1])

    lags = np.arange(-40, 41, 2)
    scan = [phi(int(k)) for k in lags]
    k = int(np.argmax(scan))
    first_voiced = int(np.argmax(voiced)) * HOP if voiced.any() else None
    last_voiced = (n - int(np.argmax(voiced[::-1]))) * HOP if voiced.any() else None
    spoken = [t for t in timings if t.phoneme.strip() and t.phoneme not in ".,!?;:ˈˌ"]
    return {"phi_at_0": round(phi(0), 3), "peak_lag_s": round(float(lags[k]) * HOP, 2), "peak_phi": round(scan[k], 3),
            "first_voiced_s": first_voiced, "first_phoneme_s": round(spoken[0].start, 3) if spoken else None,
            "last_voiced_s": last_voiced, "last_phoneme_end_s": round(spoken[-1].end, 3) if spoken else None}


def envelope(pcm, cues) -> dict:
    a = V.cue_audio_agreement(pcm, SR, cues, neutral=V.CUE_NEUTRAL)
    a["pass"] = a["phi"] >= V.CUE_PHI_MIN and not (a["best_far_phi"] is not None and a["best_far_phi"] > a["phi"] + V.CUE_PHI_MARGIN)
    return a


def rhubarb_cues(settings: Settings, wav: Path, text: str, tmp: Path) -> list:
    out = tmp / (wav.stem + ".json")
    cmd = [sys.executable, str(settings.char_root / "tools" / "cues.py"), str(wav), "--method", "rhubarb", "--text", text, "-o", str(out)]
    subprocess.run(cmd, check=True, capture_output=True, env={**os.environ, "RHUBARB": str(lipsync.locate(settings)[0])})
    return json.loads(out.read_text(encoding="utf-8"))["mouthCues"]


def main(argv: list[str]) -> None:
    if free_gb() < 1.0:
        sys.exit("less than 1 GB free RAM: not starting")
    out = Path(argv[0])
    gens = [Path(a) for a in argv[1:] if not a.startswith("--synth") and "=" not in a]
    synth = [a.split("=", 1) for a in argv[1:] if "=" in a]
    S = Settings()
    timed = Timed(S)
    rows, lib = [], {}
    for g in gens:
        chars = json.loads((g / "library.json").read_text(encoding="utf-8"))["characters"]
        lib.update(chars)
        for cjs in sorted(g.glob("scenes/*/*.cues.js")):
            doc = load_js(cjs)
            md = doc["metadata"]
            wav = cjs.parent / md["soundFile"]
            who = wav.stem.rsplit("-", 1)[0]
            c = chars[who]
            audio, sr, timings = timed(md["text"], c["voice"], c.get("speed", 1.0), c.get("lang", "en-us"))
            same = wav_bytes(audio, sr)[44:] == wav.read_bytes()[44:] or np.array_equal(pcm16(wav_bytes(audio, sr)), pcm16(wav))
            row = {"film": g.name, "scene": cjs.parent.name, "who": who, "text": md["text"], "method": md.get("method"),
                   "reproduces_clip": bool(same)}
            if same:
                length = len(audio) / sr
                row["phonemes"] = score_vs_phonemes(timings, doc["mouthCues"], length)
                row["envelope"] = envelope(decode(wav), doc["mouthCues"])
                row["timeline_vs_audio"] = timeline_vs_audio(timings, decode(wav))
            rows.append(row)
            print(row["scene"], who, row["reproduces_clip"], row.get("envelope", {}).get("pass"), row.get("phonemes", {}).get("vowel_peak_lag_s"), md["text"][:50], flush=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        for i, (who, text) in enumerate(synth):
            who = who.removeprefix("--synth").lstrip(" =")
            c = lib[who]
            audio, sr, timings = timed(text, c["voice"], c.get("speed", 1.0), c.get("lang", "en-us"))
            wav = tmp / f"{who}-synth{i}.wav"
            wav.write_bytes(wav_bytes(audio, sr))
            cues = rhubarb_cues(S, wav, text, tmp)
            row = {"film": "synth", "scene": None, "who": who, "text": text, "method": "rhubarb", "reproduces_clip": None,
                   "phonemes": score_vs_phonemes(timings, cues, len(audio) / sr), "envelope": envelope(decode(wav), cues),
                   "timeline_vs_audio": timeline_vs_audio(timings, decode(wav)),
                   "timings": [(x.phoneme, round(x.start, 3), round(x.end, 3)) for x in timings], "cues": cues}
            rows.append(row)
            print("synth", who, row["envelope"], row["phonemes"], flush=True)
    scored = [r for r in rows if "phonemes" in r]
    summary = {"clips": len(rows), "reproduced": sum(bool(r["reproduces_clip"]) for r in rows if r["film"] != "synth"),
               "envelope_pass": sum(r["envelope"]["pass"] for r in scored),
               "vowel_peak_lag_abs_max_s": max(abs(r["phonemes"]["vowel_peak_lag_s"]) for r in scored),
               "vowel_peak_lag_beyond_0.15": [r["text"] for r in scored if abs(r["phonemes"]["vowel_peak_lag_s"]) > V.CUE_PEAK_LAG_S],
               "vowel_far_better_by_margin": [r["text"] for r in scored if r["phonemes"]["vowel_best_far_phi"] > r["phonemes"]["vowel_phi"] + V.CUE_PHI_MARGIN],
               "vowel_phi_min": min(r["phonemes"]["vowel_phi"] for r in scored),
               "timeline_vs_audio_peak_lags_s": sorted(r["timeline_vs_audio"]["peak_lag_s"] for r in scored),
               "timeline_vs_audio_phi_at_0_min": min(r["timeline_vs_audio"]["phi_at_0"] for r in scored)}
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
