"""Acoustic correspondence of the final film audio with its source clips (A4 / AC-08, AC-09).

Oracle: the source WAVs in the generation, placed at the compiler's <audio data-start> schedule and mixed with the
documented transition model (acrossfade, linear 'tri' curves, over the blend), decoded and resampled by FFmpeg to
16 kHz mono exactly like the film audio. This is an independent EXPECTED dialogue track; it is not derived from
the film. Two checks:

  dialogue   per line: normalized cross-correlation (NCC) between the film and the expected track over the clip,
             searching lags within +-SEARCH_S; PASS needs NCC >= NCC_MIN, |lag| <= LAG_MAX_S, the line audible
             (RMS > AUDIBLE_DBFS: audibility only, never correspondence) and its gain within GAIN_TOL_DB of the film's
             overall dialogue gain. Overlapping (simultaneous) lines are compared with their mix.
  audio_mix  the residual film - g * expected (g fitted by least squares) must stay below max(RESID_MAX_DBFS,
             expected level - RESID_SNR_DB) in every RESID_WIN_S window: catches added tones/noise/music, wrong or extra audio, and verifies expected
             silence (a dialogue-free film must be silent: music/SFX are rejected by the screenplay layer).

Acoustic matching shows the film carries THESE recordings at THESE times. It does not prove intelligibility or
that the words are the right words (that would need ASR; not part of A4). Thresholds: docs/VERIFICATION.md.
"""
from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

SR = 16000
NCC_MIN = 0.90
LAG_MAX_S = 0.020
SEARCH_S = 0.250
AUDIBLE_DBFS = -45.0
GAIN_TOL_DB = 3.0
RESID_MAX_DBFS = -50.0       # absolute floor (expected silence)
RESID_SNR_DB = 25.0          # under dialogue: residual must be this far below the expected level (codec noise scales with it)
RESID_WIN_S = 0.25
# A5 / NEW-A5-05: the render chain attenuates 5-8 kHz by a content-dependent amount (measured: residual of correct films
# is 80-96 % in 5-8 kHz with band SNR down to 2-4 dB, while 0-5 kHz SNR is 32-50 dB). The mix residual is therefore
# measured on 0-RESID_BAND_HZ (film and expected filtered identically). Audio added only above it is not detected here.
RESID_BAND_HZ = 5000.0


def decode(path: Path, sr: int = SR) -> np.ndarray:
    """Mono float64 PCM at `sr` decoded by FFmpeg (identical path for film and source clips)."""
    import soundfile as sf

    with tempfile.TemporaryDirectory(prefix="aether-pcm-") as tmp:
        wav = Path(tmp) / "a.wav"
        proc = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_f32le", str(wav)],
                              capture_output=True, text=True)
        if proc.returncode != 0 or not wav.is_file():
            raise ValueError(f"cannot decode audio of {Path(path).name}: {proc.stderr.strip()[-200:]}")
        data, rate = sf.read(str(wav), dtype="float64", always_2d=False)
    if rate != sr:
        raise ValueError(f"{Path(path).name}: decoded at {rate} Hz, wanted {sr}")
    return np.asarray(data, dtype="float64").reshape(-1)


def dbfs(x: np.ndarray) -> float:
    if x.size == 0:
        return -120.0
    r = float(np.sqrt(np.mean(np.square(x))))
    return round(20 * math.log10(r), 1) if r > 1e-6 else -120.0


def expected_track(exp, clips: dict[str, np.ndarray], sr: int = SR) -> np.ndarray:
    """The expected dialogue track of the whole film (see module docstring)."""
    total = int(round(exp.duration * sr))
    out = np.zeros(total)
    blend = int(round(exp.blend_frames / exp.fps * sr))
    for i, sc in enumerate(exp.scenes):
        n = int(round(sc.frames / exp.fps * sr))
        track = np.zeros(n)
        for ln in sc.lines:
            x = clips.get(ln.clip_src or "")
            if x is None or ln.clip_start is None:
                continue
            a = int(round(ln.clip_start * sr))
            if a >= n:
                continue
            seg = x[: n - a]
            track[a:a + seg.size] += seg
        if blend:
            ramp = np.linspace(0.0, 1.0, blend, endpoint=False)
            if i > 0:
                track[:blend] *= ramp[: min(blend, n)]
            if i < len(exp.scenes) - 1:
                track[-blend:] *= ramp[::-1][: min(blend, n)]
        a = int(round(sc.offset_frames / exp.fps * sr))
        seg = track[: max(0, total - a)]
        out[a:a + seg.size] += seg
    return out


def lowpass(x: np.ndarray, sr: int, hz: float) -> np.ndarray:
    """Zero-phase brick-wall low-pass (FFT); the same filter is applied to the film and to the expected track."""
    if x.size == 0:
        return x
    X = np.fft.rfft(x)
    X[np.fft.rfftfreq(x.size, 1.0 / sr) > hz] = 0
    return np.fft.irfft(X, x.size)


def best_ncc(y: np.ndarray, x: np.ndarray, start: int, search: int) -> tuple[float, int]:
    """Max over lags in [-search, search] of NCC(y[start+lag : start+lag+len(x)], x). Returns (ncc, lag)."""
    n = x.size
    lo, hi = max(0, start - search), min(y.size, start + n + search)
    win = y[lo:hi]
    if win.size < n or n == 0:
        return float("nan"), 0
    xn = float(np.linalg.norm(x))
    if xn == 0:
        return float("nan"), 0
    size = 1 << int(math.ceil(math.log2(win.size + n)))
    corr = np.fft.irfft(np.fft.rfft(win, size) * np.conj(np.fft.rfft(x, size)), size)[: win.size - n + 1]
    c2 = np.concatenate([[0.0], np.cumsum(np.square(win))])
    energy = np.sqrt(np.maximum(c2[n:] - c2[:-n], 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        ncc = np.where(energy > 1e-9, corr / (energy * xn), 0.0)
    k = int(np.argmax(ncc))
    return float(ncc[k]), lo + k - start


def check_dialogue(exp, film_pcm: np.ndarray, clips: dict[str, np.ndarray], sr: int = SR) -> tuple[dict, dict]:
    """Returns (dialogue check, audio_mix check) as {status, ...} dicts."""
    ref = expected_track(exp, clips, sr)
    n = min(ref.size, film_pcm.size)
    y = np.zeros(ref.size)
    y[:n] = film_pcm[:n]
    xx = float(np.dot(ref, ref))
    gain = float(np.dot(y, ref) / xx) if xx > 0 else 0.0
    gain_db = 20 * math.log10(gain) if gain > 1e-6 else None

    lines, ok, missing = [], True, []
    search = int(round(SEARCH_S * sr))
    for ln in exp.lines:
        if not ln.clip_src or ln.clip_src not in clips or ln.clip_start is None:
            missing.append(f"{ln.scene}: {ln.text[:40]}")
            lines.append({"scene": ln.scene, "who": ln.who, "text": ln.text[:60], "status": "UNVERIFIED", "reason": "source clip unavailable"})
            continue
        sc = next(s for s in exp.scenes if s.id == ln.scene)
        a = int(round((sc.offset_frames / exp.fps + ln.clip_start) * sr))
        length = clips[ln.clip_src].size
        x = ref[a:a + length]
        ncc, lag = best_ncc(y, x, a, search)
        seg = y[a:a + length]
        level = dbfs(seg)
        lg = float(np.dot(y[a + lag:a + lag + x.size], x) / max(float(np.dot(x, x)), 1e-12)) if x.size else 0.0
        lg_db = 20 * math.log10(lg) if lg > 1e-6 else None
        problems = []
        if not (ncc >= NCC_MIN):
            problems.append(f"NCC {ncc:.3f} < {NCC_MIN}")
        if abs(lag) / sr > LAG_MAX_S:
            problems.append(f"offset {lag / sr * 1000:+.1f} ms beyond +-{LAG_MAX_S * 1000:.0f} ms")
        if level <= AUDIBLE_DBFS:
            problems.append(f"inaudible ({level} dBFS)")
        if gain_db is None or lg_db is None or abs(lg_db - gain_db) > GAIN_TOL_DB:
            problems.append(f"gain {lg_db if lg_db is None else round(lg_db, 1)} dB vs film dialogue gain {gain_db if gain_db is None else round(gain_db, 1)} dB")
        ok &= not problems
        lines.append({"scene": ln.scene, "who": ln.who, "text": ln.text[:60], "start": round(ln.start, 3), "status": "FAIL" if problems else "PASS",
                      "ncc": round(ncc, 5) if not math.isnan(ncc) else None, "lag_ms": round(lag / sr * 1000, 2), "rms_dbfs": level,
                      "gain_db": None if lg_db is None else round(lg_db, 2), "problems": problems})
    if not exp.lines:
        dialogue = {"status": "NOT_APPLICABLE", "reason": "no spoken lines in the screenplay", "lines": []}
    else:
        status = "FAIL" if not ok and any(x["status"] == "FAIL" for x in lines) else ("UNVERIFIED" if missing else "PASS")
        dialogue = {"status": status, "lines": lines, "film_dialogue_gain_db": None if gain_db is None else round(gain_db, 2),
                    "thresholds": {"ncc_min": NCC_MIN, "lag_max_ms": LAG_MAX_S * 1000, "audible_dbfs": AUDIBLE_DBFS, "gain_tol_db": GAIN_TOL_DB}}
        if missing:
            dialogue["missing_sources"] = missing

    yb, refb = lowpass(y, sr, RESID_BAND_HZ), lowpass(ref, sr, RESID_BAND_HZ)
    resid = yb - gain * refb
    ref = refb
    w = int(round(RESID_WIN_S * sr))
    hop = max(1, w // 2)
    bad, worst = [], (-120.0, 0.0, RESID_MAX_DBFS)
    min_snr = None
    for s in range(0, max(1, resid.size - w + 1), hop):
        lvl = dbfs(resid[s:s + w])
        # Reference level: the loudest of this window and its two neighbours. Lossy codecs spread quantization noise
        # around transients (pre/post-echo), so the noise next to a loud onset is judged against that onset.
        want = max(dbfs(gain * ref[max(0, s + o):max(0, s + o) + w]) for o in (-hop, 0, hop))
        allowed = max(RESID_MAX_DBFS, want - RESID_SNR_DB)
        if want > RESID_MAX_DBFS:
            min_snr = want - lvl if min_snr is None else min(min_snr, want - lvl)
        if lvl - allowed > worst[0] - worst[2]:
            worst = (lvl, s / sr, allowed)
        if lvl > allowed:
            bad.append({"t": round(s / sr, 3), "residual_dbfs": lvl, "allowed_dbfs": round(allowed, 1), "film_dbfs": dbfs(y[s:s + w])})
    extra_tail = dbfs(film_pcm[n:]) if film_pcm.size > n else -120.0
    problems = []
    if bad:
        problems.append(f"{len(bad)} window(s) with unexpected audio (first at {bad[0]['t']} s: {bad[0]['residual_dbfs']} dBFS, allowed {bad[0]['allowed_dbfs']})")
    if extra_tail > RESID_MAX_DBFS:
        problems.append(f"audio after the expected end ({extra_tail} dBFS)")
    if missing:
        mix = {"status": "UNVERIFIED", "reason": "source clips unavailable: the expected mix is incomplete"}
    else:
        mix = {"status": "FAIL" if problems else "PASS", "problems": problems, "worst_residual_dbfs": worst[0], "worst_at_s": round(worst[1], 3),
               "worst_margin_db": round(worst[2] - worst[0], 1), "min_dialogue_snr_db": None if min_snr is None else round(min_snr, 1),
               "windows_over": bad[:10], "dialogue_gain": round(gain, 4), "expected_silence": not exp.lines,
               "threshold": {"floor_dbfs": RESID_MAX_DBFS, "snr_db": RESID_SNR_DB}, "window_s": RESID_WIN_S, "band_hz": [0, RESID_BAND_HZ]}
    return dialogue, mix
