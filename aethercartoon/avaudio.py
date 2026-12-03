"""Acoustic correspondence of the final film audio with its source clips (A4 / AC-08, AC-09).

Oracle: the source WAVs in the generation, placed at the compiler's <audio data-start> schedule and mixed with the
documented transition model (acrossfade, linear 'tri' curves, over the blend), decoded and resampled by FFmpeg to
48 kHz mono on the final film's audio clock. This is an independent EXPECTED dialogue track; it is not derived from
the film. Two checks:

  dialogue   per line: normalized cross-correlation (NCC) between the film and the expected track over the clip,
             searching lags within +-SEARCH_S; PASS needs NCC >= NCC_MIN, |lag| <= LAG_MAX_S, the line audible
             (RMS > AUDIBLE_DBFS: audibility only, never correspondence) and its gain within GAIN_TOL_DB of the film's
             overall dialogue gain. Overlapping (simultaneous) lines are compared with their mix.
  audio_mix  the residual film - g * expected (g fitted by least squares) must stay below max(RESID_MAX_DBFS,
             expected level - RESID_SNR_DB) in every RESID_WIN_S window: catches added tones/noise/music, wrong or extra audio, and verifies expected
             silence (a dialogue-free film must be silent: music/SFX are rejected by the screenplay layer).

Bounded memory (A7 / AC-14): the film and the clips are decoded to temporary 48 kHz WAV files and read in windows.
Per-line metrics read exactly the samples the full-array formulation sliced; the expected track is generated per
window with the same per-sample operations (bit-identical, tested); the film gain is accumulated per block; the
0-RESID_BAND_HZ brick-wall low-pass runs on blocks of BLOCK samples with PAD samples of context on each side
(zero-padded at the film edges) instead of one FFT over the whole film. Memory then depends on BLOCK, PAD and the
longest line, not on film duration. Measured deviation from the full-film formulation: docs/campaign-a/evidence (A7).

Acoustic matching shows the film carries THESE recordings at THESE times. It does not prove intelligibility or
that the words are the right words (that would need ASR; not part of A4). Thresholds: docs/VERIFICATION.md.
"""
from __future__ import annotations

import math
import subprocess
import tempfile
from collections import OrderedDict
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path

import numpy as np

# Match the production audio clock. At 24 fps a frame is 2,000 native samples,
# but 666 2/3 samples at 16 kHz. Resampling each clip first and then rounding
# scene offsets introduced a fractional-sample phase error in a correct film.
# No alignment is fitted to the observed film, and acceptance thresholds stay
# unchanged. Fixed block/cache counts retain duration-independent working memory.
SR = 48000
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
BLOCK = 1 << 19              # samples per low-pass block (10.9 s at 48 kHz)
PAD = 1 << 16                # context on each side of a block (1.37 s at 48 kHz)
CLIP_CACHE = 16              # decoded clips kept in memory at once


def _ffmpeg_pcm(path: Path, wav: Path, sr: int) -> None:
    proc = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_f32le", str(wav)],
                          capture_output=True, text=True)
    if proc.returncode != 0 or not wav.is_file():
        raise ValueError(f"cannot decode audio of {Path(path).name}: {proc.stderr.strip()[-200:]}")


def decode(path: Path, sr: int = SR) -> np.ndarray:
    """Mono float64 PCM at `sr` decoded by FFmpeg (identical path for film and source clips)."""
    import soundfile as sf

    with tempfile.TemporaryDirectory(prefix="aether-pcm-") as tmp:
        wav = Path(tmp) / "a.wav"
        _ffmpeg_pcm(path, wav, sr)
        data, rate = sf.read(str(wav), dtype="float64", always_2d=False)
    if rate != sr:
        raise ValueError(f"{Path(path).name}: decoded at {rate} Hz, wanted {sr}")
    return np.asarray(data, dtype="float64").reshape(-1)


class ArraySource:
    """Window reads from an in-memory signal (tests, short clips)."""

    def __init__(self, x: np.ndarray):
        self.x = np.asarray(x, dtype="float64").reshape(-1)
        self.n = self.x.size

    def read(self, a: int, b: int) -> np.ndarray:
        """x[a:b] with zeros outside [0, n) (length b - a)."""
        out = np.zeros(max(0, b - a))
        lo, hi = max(a, 0), min(b, self.n)
        if lo < hi:
            out[lo - a:hi - a] = self.x[lo:hi]
        return out


class FileSource(ArraySource):
    """Window reads from a decoded mono float32 WAV on disk (memory: the window only)."""

    def __init__(self, wav: Path, sr: int):
        import soundfile as sf

        self.f = sf.SoundFile(str(wav))
        if self.f.samplerate != sr or self.f.channels != 1:
            raise ValueError(f"{wav.name}: decoded at {self.f.samplerate} Hz x{self.f.channels}, wanted {sr} Hz mono")
        self.n = self.f.frames

    def read(self, a: int, b: int) -> np.ndarray:
        out = np.zeros(max(0, b - a))
        lo, hi = max(a, 0), min(b, self.n)
        if lo < hi:
            self.f.seek(lo)
            out[lo - a:hi - a] = self.f.read(hi - lo, dtype="float64", always_2d=False)
        return out

    def close(self) -> None:
        self.f.close()


class ClipStore(Mapping):
    """Source clips decoded once to temporary WAVs; arrays are loaded on access with a small LRU (bounded memory).
    A clip that FFmpeg cannot decode is absent (the dialogue check then reports it UNVERIFIED, as before)."""

    def __init__(self, tmp: Path, lines, sr: int):
        self.sr, self.paths, self.errors, self._lru = sr, {}, [], OrderedDict()
        for ln in lines:
            if ln.wav is None or ln.clip_src in self.paths:
                continue
            wav = tmp / f"clip{len(self.paths)}.wav"
            try:
                _ffmpeg_pcm(ln.wav, wav, sr)
                self.paths[ln.clip_src] = wav
            except ValueError as e:
                self.errors.append(str(e))

    def __getitem__(self, src: str) -> np.ndarray:
        if src not in self.paths:
            raise KeyError(src)
        if src in self._lru:
            self._lru.move_to_end(src)
            return self._lru[src]
        import soundfile as sf

        x, rate = sf.read(str(self.paths[src]), dtype="float64", always_2d=False)
        if rate != self.sr:
            raise ValueError(f"{src}: decoded at {rate} Hz, wanted {self.sr}")
        x = np.asarray(x, dtype="float64").reshape(-1)
        self._lru[src] = x
        while len(self._lru) > CLIP_CACHE:
            self._lru.popitem(last=False)
        return x

    def __iter__(self):
        return iter(self.paths)

    def __len__(self) -> int:
        return len(self.paths)


@contextmanager
def decoded(film: Path, lines, sr: int = SR):
    """Decode the film and its source clips to temporary WAVs: yields (film source or ValueError, ClipStore).
    Disk: 64 KB per second of film plus the clips, removed on exit."""
    with tempfile.TemporaryDirectory(prefix="aether-pcm-") as tmp:
        clips = ClipStore(Path(tmp), lines, sr)
        src = None
        try:
            wav = Path(tmp) / "film.wav"
            _ffmpeg_pcm(film, wav, sr)
            src = FileSource(wav, sr)
            yield src, clips
        except ValueError as e:
            if src is not None:
                raise
            yield e, clips
        finally:
            if src is not None:
                src.close()


def check_film_audio(exp, film: Path, sr: int = SR) -> tuple[dict, dict]:
    """Decode + dialogue/audio_mix checks of a film with bounded memory (the verify_film audio path)."""
    with decoded(film, [*exp.lines, *exp.sfx], sr) as (src, clips):
        if isinstance(src, ValueError):
            raise src
        return check_dialogue(exp, src, clips, sr)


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
        for ln in _items(sc):
            x = clips.get(ln.clip_src or "")
            if x is None or ln.clip_start is None:
                continue
            a = int(round(ln.clip_start * sr))
            if a >= n:
                continue
            seg = x[: n - a]
            track[a:a + seg.size] += seg if ln.gain == 1.0 else seg * ln.gain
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


def _scene_spans(exp, sr: int):
    total = int(round(exp.duration * sr))
    blend = int(round(exp.blend_frames / exp.fps * sr))
    ramp = np.linspace(0.0, 1.0, blend, endpoint=False) if blend else None
    for i, sc in enumerate(exp.scenes):
        n = int(round(sc.frames / exp.fps * sr))
        o = int(round(sc.offset_frames / exp.fps * sr))
        yield i, sc, n, o, min(n, max(0, total - o)), blend, ramp


def _items(sc) -> list:
    """The clips of one scene in the expected mix: its lines (weight 1) and, A8, its sound effects (weight = volume)."""
    return [*sc.lines, *getattr(sc, "sfx", [])]


def expected_segment(exp, clips, a: int, b: int, sr: int = SR, skip=None) -> np.ndarray:
    """expected_track(exp, clips, sr)[a:b] for 0 <= a <= b, computed for this window only. Every sample goes through
    the same floating-point operations in the same order as in expected_track (bit-identical; tested).
    `skip`: one item (line or sound effect) left out (A8: the per-sound check removes everything else)."""
    total = int(round(exp.duration * sr))
    b = min(b, total)
    out = np.zeros(max(0, b - a))
    if b <= a:
        return out
    last = len(exp.scenes) - 1
    for i, sc, n, o, lim, blend, ramp in _scene_spans(exp, sr):
        s0, s1 = max(0, a - o), min(lim, b - o)                # scene-local samples this window needs
        if s0 >= s1:
            continue
        tr = np.zeros(s1 - s0)
        for ln in _items(sc):
            if ln is skip:
                continue
            x = clips.get(ln.clip_src or "")
            if x is None or ln.clip_start is None:
                continue
            c = int(round(ln.clip_start * sr))
            if c >= n:
                continue
            c0, c1 = max(s0, c), min(s1, c + min(x.size, n - c))
            if c0 < c1:
                tr[c0 - s0:c1 - s0] += x[c0 - c:c1 - c] if ln.gain == 1.0 else x[c0 - c:c1 - c] * ln.gain
        if blend:
            m = min(blend, n)
            if i > 0:                                          # track[:blend] *= ramp[:m]
                lo, hi = s0, min(s1, m)
                if lo < hi:
                    tr[lo - s0:hi - s0] *= ramp[lo:hi]
            if i < last:                                       # track[-blend:] *= ramp[::-1][:m] (positions n-m .. n)
                lo, hi = max(s0, n - m), s1
                if lo < hi:
                    tr[lo - s0:hi - s0] *= ramp[::-1][lo - (n - m):hi - (n - m)]
        out[o + s0 - a:o + s1 - a] += tr
    return out


def check_sfx(exp, film_pcm, clips, gain: float, sr: int = SR) -> list[dict]:
    """A8: per compiled sound-effect clip, is THIS recording in the film at THIS time and level? Everything else the
    film should contain (all lines and the other sounds, times the film's fitted gain) is removed from the film around
    the clip; the remainder must match the clip x volume: NCC >= NCC_MIN at a lag within +-LAG_MAX_S (searched over
    +-SEARCH_S), gain within GAIN_TOL_DB of the film gain, and audible. Both signals are compared on 0-RESID_BAND_HZ,
    the band the mix residual uses (the render chain attenuates 5-8 kHz by a content-dependent amount: NEW-A5-05).
    A missing, replaced, shifted, wrongly scaled or inaudible sound fails here; extra audio fails audio_mix."""
    film = film_pcm if hasattr(film_pcm, "read") else ArraySource(film_pcm)
    N = int(round(exp.duration * sr))
    search = int(round(SEARCH_S * sr))
    out = []
    for x in exp.sfx:
        base = {"scene": x.scene, "clip": x.clip_id, "keys": x.keys, "start": round(x.start, 3), "volume": x.volume}
        if x.clip_src not in clips:
            out.append({**base, "status": "UNVERIFIED", "reason": "sound file could not be decoded"})
            continue
        a = int(round(x.start * sr))
        lo, hi = max(0, a - search), min(N, a + clips[x.clip_src].size + search)
        if a >= N or hi <= lo:
            out.append({**base, "status": "FAIL", "problems": ["starts after the end of the film"]})
            continue
        allw = expected_segment(exp, clips, lo, hi, sr)
        others = expected_segment(exp, clips, lo, hi, sr, skip=x)
        own = (allw - others)[a - lo:]
        own = own[: max(0, min(own.size, clips[x.clip_src].size))]
        y = film.read(lo, hi)
        y = np.pad(y, (0, max(0, (hi - lo) - y.size)))[: hi - lo]
        rest = lowpass(y - gain * others, sr, RESID_BAND_HZ)
        own_f = lowpass(np.pad(own, (a - lo, (hi - lo) - (a - lo) - own.size)), sr, RESID_BAND_HZ)[a - lo:a - lo + own.size]
        problems = []
        level = dbfs(gain * own_f)
        if own_f.size == 0 or level <= AUDIBLE_DBFS:
            out.append({**base, "status": "UNVERIFIED", "rms_dbfs": level, "reason": f"too quiet to verify ({level} dBFS at the film gain)"})
            continue
        ncc, lag = _ncc_window(rest, lo, own_f, a)
        seg = rest[a + lag - lo:a + lag - lo + own_f.size]
        lg = float(np.dot(seg, own_f[: seg.size]) / max(float(np.dot(own_f[: seg.size], own_f[: seg.size])), 1e-12)) if seg.size else 0.0
        rel_db = 20 * math.log10(lg / gain) if lg > 1e-9 and gain > 1e-9 else None
        if not (ncc >= NCC_MIN):
            problems.append(f"NCC {ncc:.3f} < {NCC_MIN} (this sound is not in the film at this time)")
        if abs(lag) / sr > LAG_MAX_S:
            problems.append(f"offset {lag / sr * 1000:+.1f} ms beyond +-{LAG_MAX_S * 1000:.0f} ms")
        if rel_db is None or abs(rel_db) > GAIN_TOL_DB:
            problems.append(f"level {rel_db if rel_db is None else round(rel_db, 1)} dB relative to the declared volume (tolerance +-{GAIN_TOL_DB} dB)")
        out.append({**base, "status": "FAIL" if problems else "PASS", "ncc": None if math.isnan(ncc) else round(ncc, 5),
                    "lag_ms": round(lag / sr * 1000, 2), "rms_dbfs": level, "level_db": None if rel_db is None else round(rel_db, 2),
                    "problems": problems})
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
    lo, hi = max(0, start - search), min(y.size, start + x.size + search)
    return _ncc_window(y[lo:hi], lo, x, start)


def _ncc_window(win: np.ndarray, lo: int, x: np.ndarray, start: int) -> tuple[float, int]:
    """best_ncc on the pre-cut window y[lo:hi] (the only samples it reads)."""
    n = x.size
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


def check_dialogue(exp, film_pcm, clips, sr: int = SR) -> tuple[dict, dict]:
    """Returns (dialogue check, audio_mix check) as {status, ...} dicts.
    film_pcm: an array, ArraySource or FileSource; clips: a mapping clip_src -> array (dict or ClipStore)."""
    film = film_pcm if hasattr(film_pcm, "read") else ArraySource(film_pcm)
    N = int(round(exp.duration * sr))                          # the expected track's length; y = film zero-padded/cut to N
    seg = lambda a, b: expected_segment(exp, clips, a, b, sr)
    yref = lambda a, b: film.read(a, min(b, N)) if a < N else np.zeros(0)

    # Film dialogue gain (least squares over the whole film), accumulated per block.
    xx = xy = 0.0
    for a in range(0, N, BLOCK):
        r, y = seg(a, a + BLOCK), yref(a, a + BLOCK)
        xx += float(np.dot(r, r))
        xy += float(np.dot(y, r))
    gain = xy / xx if xx > 0 else 0.0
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
        x = seg(a, a + length) if a < N else np.zeros(0)
        lo, hi = max(0, a - search), min(N, a + x.size + search)
        ncc, lag = _ncc_window(yref(lo, hi), lo, x, a)
        level = dbfs(yref(a, a + length))
        lg = float(np.dot(yref(a + lag, a + lag + x.size), x) / max(float(np.dot(x, x)), 1e-12)) if x.size else 0.0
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

    w = int(round(RESID_WIN_S * sr))
    hop = max(1, w // 2)
    bad, worst = [], (-120.0, 0.0, RESID_MAX_DBFS)
    min_snr = None
    starts = range(0, max(1, N - w + 1), hop)
    per = max(1, BLOCK // hop)                                 # windows evaluated per block
    for k in range(0, len(starts), per):
        group = starts[k:k + per]
        r0, r1 = max(0, group[0] - hop), min(N, group[-1] + w + hop)       # samples these windows read
        p0, p1 = max(0, r0 - PAD), min(N, r1 + PAD)
        ref_p, y_p = seg(p0, p1), yref(p0, p1)
        resid = lowpass(y_p - gain * ref_p, sr, RESID_BAND_HZ)            # = lowpass(y) - gain * lowpass(ref) (linear)
        refb = lowpass(ref_p, sr, RESID_BAND_HZ)
        for s in group:
            lvl = dbfs(resid[s - p0:min(s + w, N) - p0])
            # Reference level: the loudest of this window and its two neighbours. Lossy codecs spread quantization noise
            # around transients (pre/post-echo), so the noise next to a loud onset is judged against that onset.
            want = max(dbfs(gain * refb[max(0, s + o) - p0:min(max(0, s + o) + w, N) - p0]) for o in (-hop, 0, hop))
            allowed = max(RESID_MAX_DBFS, want - RESID_SNR_DB)
            if want > RESID_MAX_DBFS:
                min_snr = want - lvl if min_snr is None else min(min_snr, want - lvl)
            if lvl - allowed > worst[0] - worst[2]:
                worst = (lvl, s / sr, allowed)
            if lvl > allowed:
                bad.append({"t": round(s / sr, 3), "residual_dbfs": lvl, "allowed_dbfs": round(allowed, 1), "film_dbfs": dbfs(yref(s, s + w))})
    # Audio after the expected end, accumulated per block.
    sq, cnt = 0.0, 0
    for a in range(N, film.n, BLOCK):
        t = film.read(a, min(a + BLOCK, film.n))
        sq, cnt = sq + float(np.dot(t, t)), cnt + t.size
    r = math.sqrt(sq / cnt) if cnt else 0.0
    extra_tail = round(20 * math.log10(r), 1) if r > 1e-6 else -120.0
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
               "windows_over": bad[:10], "dialogue_gain": round(gain, 4), "expected_silence": not exp.lines and not getattr(exp, "sfx", []),
               "threshold": {"floor_dbfs": RESID_MAX_DBFS, "snr_db": RESID_SNR_DB}, "window_s": RESID_WIN_S, "band_hz": [0, RESID_BAND_HZ]}
    return dialogue, mix
