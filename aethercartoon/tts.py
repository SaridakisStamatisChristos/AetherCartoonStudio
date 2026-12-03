"""Local Kokoro ONNX speech (CPU) with a validated, content-addressed cache.

Key (full SHA-256) = text, voice, exact speed (repr, no rounding), lang, speech stage version and the TTS
runtime identity (kokoro-onnx / onnxruntime / phonemizer / espeakng-loader versions, model + voices SHA-256).
Objects live in cache/speech/<key>.wav with a record (cache.CacheStore); a hit is trusted only after its
bytes, WAV header and sample count match the record. `force=True` never reads the cache (AC-06).

Determinism (A6, NEW-A5-06): the Kokoro v1.0 graph has random ops (RandomUniformLike / RandomNormalLike in the
decoder's sine source). ONNX Runtime seeds each from random_device when the session is built and advances the stream
on every run, so a line's audio depended on the process and on how many lines that session had already spoken (which
cache hits change). Every synthesis therefore runs on a fresh session built right after onnxruntime.set_seed(SEED):
the same request gives the same samples in any process and in any order (same machine/runtime; ~0.7 s per
synthesized line, nothing on a cache hit).
"""
from __future__ import annotations

import math
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .cache import CacheStore, validate_wav
from .config import AetherError, Settings
from .util import stable_hash

ENGLISH_LANGS = ("en-us", "en-gb")
MIN_PEAK = 1e-3
STAGE_VERSION = 3        # 3: seeded fresh session per synthesis (A6)
SEED = 20261130
_SEED_LOCK = threading.Lock()   # set_seed is process-global: seed + build a session atomically


@dataclass
class SpeechClip:
    key: str
    path: Path
    voice: str
    text: str
    duration: float
    sample_rate: int
    cached: bool
    meta: dict


def speech_key(text: str, voice: str, speed: float, lang: str, identity: dict) -> str:
    """Content address of one utterance: binds the WAV to its request and the TTS runtime identity."""
    return stable_hash({"v": STAGE_VERSION, "seed": SEED, "text": text.strip(), "voice": voice, "speed": repr(float(speed)),
                        "lang": lang, "tts": identity})


def validate_request(text: str, voice: str, speed: float, lang: str, known_voices=None) -> str:
    text = (text or "").strip()
    if not text:
        raise AetherError("speech: empty text")
    if lang not in ENGLISH_LANGS:
        raise AetherError(f"speech: language {lang!r} is not verified; use one of {ENGLISH_LANGS}")
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not math.isfinite(speed) or not (0.5 <= float(speed) <= 2.0):
        raise AetherError(f"speech: speed {speed!r} outside 0.5..2.0")
    if known_voices is not None and voice not in known_voices:
        raise AetherError(f"speech: unknown Kokoro voice {voice!r}")
    return text


class SpeechEngine:
    def __init__(self, settings: Settings, *, force: bool = False):
        self.settings = settings
        self.force = force
        self.store = CacheStore(settings.cache_dir, "speech", ".wav")
        self.dir = self.store.dir
        self._kokoro = None
        self._fresh = False      # the current session has not run yet (its random streams are at the seed)
        self._identity = None
        self.stats = {"synthesized": 0, "reused": 0, "synth_seconds": 0.0}

    # -- model -------------------------------------------------------------------------------------
    def identity(self) -> dict:
        if self._identity is None:
            for p in (self.settings.model_path, self.settings.voices_path):
                if not p.is_file():
                    raise AetherError(f"Kokoro file missing: {p} (run install.ps1)")
            from .provenance import tts_identity

            self._identity = tts_identity(self.settings)
        return self._identity

    def model_id(self) -> str:
        return stable_hash(self.identity())[:16]

    def kokoro(self):
        if self._kokoro is None:
            os.environ.setdefault("ONNX_PROVIDER", "CPUExecutionProvider")
            self.identity()
            from kokoro_onnx import Kokoro  # imported lazily: cache hits need no model session

            self._kokoro = Kokoro.from_session(self._seeded_session(), str(self.settings.voices_path))
            self._fresh = True
        return self._kokoro

    def _seeded_session(self):
        import onnxruntime
        from kokoro_onnx import create_session

        with _SEED_LOCK:
            onnxruntime.set_seed(SEED)
            return create_session(str(self.settings.model_path))

    def voices(self) -> list[str]:
        """Voice ids. Without a running session they are read from the voices archive's index, exactly what
        kokoro_onnx.Kokoro.get_voices returns (sorted keys of np.load(voices_path)); A7: a fully cached production no
        longer loads the ~400 MB ONNX model just to validate voices."""
        if self._kokoro is not None:
            return sorted(self._kokoro.get_voices())
        self.identity()
        import numpy as np

        with np.load(str(self.settings.voices_path)) as z:
            return sorted(z.keys())

    def provider(self) -> str:
        return self.kokoro().sess.get_providers()[0]

    # -- synthesis ---------------------------------------------------------------------------------
    def key(self, text: str, voice: str, speed: float, lang: str) -> str:
        return speech_key(text, voice, speed, lang, self.identity())

    def speak(self, text: str, voice: str, speed: float = 1.0, lang: str = "en-us") -> SpeechClip:
        from .locking import FileLock

        text = validate_request(text, voice, speed, lang)
        key = self.key(text, voice, speed, lang)
        # One writer per key across processes; re-check the cache after the lock is ours (A3).
        with FileLock(self.store.root / "locks" / f"speech-{key}.lock", what=f"speech {key[:10]}"):
            return self._speak_locked(text, voice, speed, lang, key)

    def _speak_locked(self, text, voice, speed, lang, key) -> SpeechClip:
        if not self.force:
            rec = self.store.lookup(key, lambda p, meta: _wav_meta_problem(p, meta))
            if rec:
                self.stats["reused"] += 1
                m = rec["meta"]
                return SpeechClip(key, self.store.path(key), voice, text, m["duration_s"], m["sample_rate"], True, m)

        import numpy as np
        import soundfile as sf

        kokoro = self.kokoro()
        validate_request(text, voice, speed, lang, kokoro.get_voices())
        if not self._fresh:
            kokoro.sess = self._seeded_session()
        self._fresh = False
        t0 = time.perf_counter()
        samples, sr = kokoro.create(text, voice=voice, speed=float(speed), lang=lang)
        elapsed = time.perf_counter() - t0
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if samples.size == 0 or not np.all(np.isfinite(samples)):
            raise AetherError(f"speech: Kokoro returned empty or non-finite audio for {text[:40]!r}")
        peak = float(np.max(np.abs(samples)))
        if peak < MIN_PEAK:
            raise AetherError(f"speech: Kokoro returned silence for {text[:40]!r}")
        rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f".{key}.{os.getpid()}.{time.monotonic_ns()}.tmp.wav"     # unique per attempt
        try:
            sf.write(tmp, samples, sr, subtype="PCM_16")
            wav_meta = validate_wav(tmp)
            meta = {**wav_meta, "text": text, "voice": voice, "speed": float(speed), "lang": lang, "model": self.model_id(),
                    "synth_s": round(elapsed, 3), "rms_dbfs": round(20 * math.log10(max(rms, 1e-9)), 1),
                    "peak_dbfs": round(20 * math.log10(peak), 1), "provider": kokoro.sess.get_providers()[0]}
            self.store.publish(key, tmp, meta, {"tts": self.identity()})
        finally:
            if tmp.exists():
                tmp.unlink()
        self.stats["synthesized"] += 1
        self.stats["synth_seconds"] += elapsed
        return SpeechClip(key, self.store.path(key), voice, text, meta["duration_s"], int(sr), False, meta)


def _wav_meta_problem(path: Path, meta: dict) -> str | None:
    try:
        measured = validate_wav(path)
    except AetherError as exc:
        return str(exc)
    for key, value in measured.items():
        recorded = meta.get(key)
        valid_type = (type(recorded) is int if key != "duration_s"
                      else type(recorded) in (int, float))
        if not valid_type or recorded != value:
            return f"WAV {key} {recorded!r} != measured {value!r}"
    return None
