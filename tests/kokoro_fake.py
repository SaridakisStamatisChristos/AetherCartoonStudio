"""Model-free stand-ins for kokoro_onnx + onnxruntime that keep ONNX Runtime's random-op semantics (A6, NEW-A5-06):
a session's random stream is seeded when the session is built (from onnxruntime.set_seed, else from the OS) and
advances on every run. Code that reuses one session therefore gets order-dependent audio, as with the real model.
"""
from __future__ import annotations

import sys
import types

import numpy as np

ORT = types.SimpleNamespace(seed=None, seeds_set=0)


def _set_seed(seed: int) -> None:
    ORT.seed = int(seed)
    ORT.seeds_set += 1


class FakeSession:
    built = 0

    def __init__(self):
        FakeSession.built += 1
        self.rng = np.random.default_rng(ORT.seed)          # None -> OS entropy, like random_device

    def get_providers(self):
        return ["CPUExecutionProvider"]


class FakeKokoro:
    calls = 0
    voices = ["af_heart", "am_adam"]

    def __init__(self, *_):
        self.sess = FakeSession()

    @classmethod
    def from_session(cls, session, voices_path, *_, **__):
        obj = cls.__new__(cls)
        obj.sess = session
        return obj

    def get_voices(self):
        return list(self.voices)

    def create(self, text, voice, speed, lang):
        FakeKokoro.calls += 1
        t = np.linspace(0, 1, 24000, dtype=np.float32)
        noise = self.sess.rng.standard_normal(t.size).astype(np.float32) * 1e-2   # the graph's noise source
        return (0.3 * np.sin(2 * np.pi * 220 * t) + noise).astype(np.float32), 24000


def install(monkeypatch, kokoro_cls=FakeKokoro) -> None:
    ORT.seed, ORT.seeds_set = None, 0
    FakeSession.built = 0
    FakeKokoro.calls = 0
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=kokoro_cls, create_session=lambda path: FakeSession()))
    monkeypatch.setitem(sys.modules, "onnxruntime", types.SimpleNamespace(set_seed=_set_seed))
