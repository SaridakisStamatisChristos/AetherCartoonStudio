"""Local Kokoro ONNX speech (CPU) with a content-addressed cache.

Cache key = hash(text, voice, speed, lang, model SHA-256, voices SHA-256). Each entry is
cache/speech/<key>.wav + <key>.json (voice, duration, levels). Lines already in the cache are never
re-synthesized; the Kokoro session is loaded lazily, once, only if something is missing.
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .config import AetherError, Settings
from .util import read_json, sha256_file, stable_hash, write_json

ENGLISH_LANGS = ("en-us", "en-gb")
MIN_PEAK = 1e-3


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


def validate_request(text: str, voice: str, speed: float, lang: str, known_voices=None) -> str:
    text = (text or "").strip()
    if not text:
        raise AetherError("speech: empty text")
    if lang not in ENGLISH_LANGS:
        raise AetherError(f"speech: language {lang!r} is not verified; use one of {ENGLISH_LANGS}")
    if not (0.5 <= float(speed) <= 2.0):
        raise AetherError(f"speech: speed {speed} outside 0.5..2.0")
    if known_voices is not None and voice not in known_voices:
        raise AetherError(f"speech: unknown Kokoro voice {voice!r}")
    return text


class SpeechEngine:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.dir = settings.cache_dir / "speech"
        self._kokoro = None
        self._model_id = None
        self.stats = {"synthesized": 0, "reused": 0, "synth_seconds": 0.0}

    # -- model -------------------------------------------------------------------------------------
    def model_id(self) -> str:
        if self._model_id is None:
            for p in (self.settings.model_path, self.settings.voices_path):
                if not p.is_file():
                    raise AetherError(f"Kokoro file missing: {p} (run install.ps1)")
            self._model_id = stable_hash([sha256_file(self.settings.model_path), sha256_file(self.settings.voices_path)])[:16]
        return self._model_id

    def kokoro(self):
        if self._kokoro is None:
            os.environ.setdefault("ONNX_PROVIDER", "CPUExecutionProvider")
            self.model_id()
            from kokoro_onnx import Kokoro  # imported lazily: cache hits need no model

            self._kokoro = Kokoro(str(self.settings.model_path), str(self.settings.voices_path))
        return self._kokoro

    def voices(self) -> list[str]:
        return sorted(self.kokoro().get_voices())

    def provider(self) -> str:
        return self.kokoro().sess.get_providers()[0]

    # -- synthesis ---------------------------------------------------------------------------------
    def key(self, text: str, voice: str, speed: float, lang: str) -> str:
        return stable_hash({"text": text.strip(), "voice": voice, "speed": round(float(speed), 3), "lang": lang, "model": self.model_id()})[:20]

    def speak(self, text: str, voice: str, speed: float = 1.0, lang: str = "en-us") -> SpeechClip:
        text = validate_request(text, voice, speed, lang)
        key = self.key(text, voice, speed, lang)
        wav, meta_path = self.dir / f"{key}.wav", self.dir / f"{key}.json"
        if wav.is_file() and meta_path.is_file():
            meta = read_json(meta_path)
            self.stats["reused"] += 1
            return SpeechClip(key, wav, voice, text, meta["duration_s"], meta["sample_rate"], True, meta)

        import numpy as np
        import soundfile as sf

        kokoro = self.kokoro()
        validate_request(text, voice, speed, lang, kokoro.get_voices())
        t0 = time.perf_counter()
        samples, sr = kokoro.create(text, voice=voice, speed=float(speed), lang=lang)
        elapsed = time.perf_counter() - t0
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if samples.size == 0 or not np.all(np.isfinite(samples)):
            raise AetherError(f"speech: Kokoro returned empty or non-finite audio for {text[:40]!r}")
        peak = float(np.max(np.abs(samples)))
        rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
        if peak < MIN_PEAK:
            raise AetherError(f"speech: Kokoro returned silence for {text[:40]!r}")
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = wav.with_suffix(".tmp.wav")
        sf.write(tmp, samples, sr, subtype="PCM_16")
        os.replace(tmp, wav)
        meta = {
            "text": text, "voice": voice, "speed": float(speed), "lang": lang, "model": self.model_id(),
            "sample_rate": int(sr), "duration_s": round(samples.size / sr, 3), "synth_s": round(elapsed, 3),
            "rms_dbfs": round(20 * math.log10(max(rms, 1e-9)), 1), "peak_dbfs": round(20 * math.log10(peak), 1),
            "provider": kokoro.sess.get_providers()[0],
        }
        write_json(meta_path, meta)
        self.stats["synthesized"] += 1
        self.stats["synth_seconds"] += elapsed
        return SpeechClip(key, wav, voice, text, meta["duration_s"], int(sr), False, meta)
