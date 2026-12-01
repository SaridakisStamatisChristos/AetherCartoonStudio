"""A8 synthetic sound effects for the long-form fixtures: deterministic, generated here (no third-party recordings).

    python scripts/bench/sfx.py -o examples/bench/sfx

Writes 24 kHz mono 16-bit WAVs, each normalised to a -6 dBFS peak (never clipped): whoosh (swept filtered noise), cheer (noisy vowel-like burst with a tremolo),
tick (short click), bark (two pitched bursts). Output depends only on this file (seeded generator); the committed
files are checked against a regeneration (tests/test_bench_fixtures.py, within 1 LSB).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 24000


def _env(n: int, attack: float, release: float) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.clip(t / attack, 0, 1)
    r = np.clip((n / SR - t) / release, 0, 1)
    return a * r


def _lowpass(x: np.ndarray, alpha: np.ndarray | float) -> np.ndarray:
    y = np.zeros_like(x)
    acc = 0.0
    al = np.broadcast_to(np.asarray(alpha, dtype=float), x.shape)
    for i in range(x.size):
        acc += al[i] * (x[i] - acc)
        y[i] = acc
    return y


def whoosh(rng) -> np.ndarray:
    n = int(0.40 * SR)
    sweep = np.linspace(0.02, 0.35, n) ** 1.5
    return 0.55 * _lowpass(rng.standard_normal(n), sweep) * _env(n, 0.12, 0.2) / 0.35


def cheer(rng) -> np.ndarray:
    n = int(0.60 * SR)
    t = np.arange(n) / SR
    voice = sum(np.sin(2 * np.pi * f * t) / k for k, f in enumerate((310, 620, 930, 1240), start=1))
    noise = _lowpass(rng.standard_normal(n), 0.25)
    return 0.30 * (voice + 1.5 * noise) * (0.6 + 0.4 * np.sin(2 * np.pi * 7 * t)) * _env(n, 0.05, 0.25)


def tick(rng) -> np.ndarray:
    n = int(0.06 * SR)
    t = np.arange(n) / SR
    return 0.7 * np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 90)


def bark(rng) -> np.ndarray:
    def one(f0: float, dur: float) -> np.ndarray:
        n = int(dur * SR)
        t = np.arange(n) / SR
        f = f0 * (1.0 + 0.35 * np.exp(-t * 25))
        ph = 2 * np.pi * np.cumsum(f) / SR
        tone = sum(np.sin(k * ph) / k for k in range(1, 6))
        return 0.45 * (tone + 0.4 * _lowpass(rng.standard_normal(n), 0.4)) * _env(n, 0.01, 0.08)
    gap = np.zeros(int(0.08 * SR))
    return np.concatenate([one(420, 0.16), gap, one(380, 0.14)])


SOUNDS = {"whoosh": whoosh, "cheer": cheer, "tick": tick, "bark": bark}


PEAK = 0.5             # -6 dBFS: headroom for the mix (A8: a full-scale, clipped whoosh was limited again in the render chain)


def render(name: str) -> np.ndarray:
    rng = np.random.default_rng(sorted(SOUNDS).index(name) + 101)
    x = SOUNDS[name](rng)
    x = x * (PEAK / float(np.max(np.abs(x))))
    return np.round(x * 32767).astype(np.int16)


def write_all(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in sorted(SOUNDS):
        p = out / f"{name}.wav"
        sf.write(p, render(name), SR, subtype="PCM_16")
        paths.append(p)
    return paths


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-o", "--out", type=Path, required=True)
    for p in write_all(ap.parse_args().out):
        print(p)


if __name__ == "__main__":
    main()
