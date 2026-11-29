"""Unit tests: hashing, SRT stamps, speech validation and cache behaviour (Kokoro replaced by a fake)."""
import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from aethercartoon import tts, util
from aethercartoon.config import AetherError, Settings


def test_stable_hash_ignores_key_order():
    assert util.stable_hash({"a": 1, "b": [1, 2]}) == util.stable_hash({"b": [1, 2], "a": 1})
    assert util.stable_hash({"a": 1}) != util.stable_hash({"a": 2})


@pytest.mark.parametrize("t,expected", [(0, "00:00:00,000"), (1.9996, "00:00:02,000"), (61.25, "00:01:01,250"), (3725.5, "01:02:05,500")])
def test_srt_stamp(t, expected):
    assert util.srt_stamp(t) == expected


@pytest.mark.parametrize("text,voice,speed,lang", [("", "af_heart", 1.0, "en-us"), ("hi", "af_heart", 3.0, "en-us"), ("hi", "af_heart", 1.0, "el")])
def test_validate_request_rejects(text, voice, speed, lang):
    with pytest.raises(AetherError):
        tts.validate_request(text, voice, speed, lang)


def test_validate_unknown_voice():
    with pytest.raises(AetherError, match="unknown"):
        tts.validate_request("hi", "zz_nobody", 1.0, "en-us", ["af_heart"])


class FakeKokoro:
    calls = 0

    def __init__(self, *_):
        self.sess = types.SimpleNamespace(get_providers=lambda: ["CPUExecutionProvider"])

    def get_voices(self):
        return ["af_heart", "am_adam"]

    def create(self, text, voice, speed, lang):
        FakeKokoro.calls += 1
        t = np.linspace(0, 1, 24000, dtype=np.float32)
        return 0.3 * np.sin(2 * np.pi * 220 * t), 24000


class SilentKokoro(FakeKokoro):
    def create(self, *a, **k):
        return np.zeros(24000, dtype=np.float32), 24000


@pytest.fixture()
def engine(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    (models / "kokoro-v1.0.onnx").write_bytes(b"model")
    (models / "voices-v1.0.bin").write_bytes(b"voices")
    s = Settings(models_dir=models, cache_dir=tmp_path / "cache")
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=FakeKokoro))
    FakeKokoro.calls = 0
    return tts.SpeechEngine(s)


def test_speech_is_cached(engine):
    a = engine.speak("Hello there.", "af_heart")
    b = engine.speak("Hello there.", "af_heart")
    assert FakeKokoro.calls == 1 and not a.cached and b.cached and a.path == b.path
    assert a.path.is_file() and a.duration == pytest.approx(1.0)
    meta = json.loads(a.path.with_suffix(".json").read_text())["meta"]
    assert meta["voice"] == "af_heart" and meta["provider"] == "CPUExecutionProvider"


def test_cache_key_depends_on_voice_and_text(engine):
    k1 = engine.key("Hello", "af_heart", 1.0, "en-us")
    assert k1 != engine.key("Hello", "am_adam", 1.0, "en-us")
    assert k1 != engine.key("Hello!", "af_heart", 1.0, "en-us")
    assert k1 != engine.key("Hello", "af_heart", 1.1, "en-us")
    assert k1 == engine.key("  Hello ", "af_heart", 1.0, "en-us")


def test_silent_audio_fails(engine, monkeypatch):
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=SilentKokoro))
    with pytest.raises(AetherError, match="silence"):
        engine.speak("Quiet", "af_heart")


def test_missing_model_fails(tmp_path):
    eng = tts.SpeechEngine(Settings(models_dir=tmp_path / "none", cache_dir=tmp_path / "c"))
    with pytest.raises(AetherError, match="missing"):
        eng.speak("Hello", "af_heart")


def test_offline_env_blocks_proxies():
    env = Settings(offline=True).env()
    assert env["npm_config_offline"] == "true" and env["HTTPS_PROXY"].startswith("http://127.0.0.1")
    assert "127.0.0.1" in env["NO_PROXY"]
    assert env["HYPERFRAMES_NO_TELEMETRY"] == "1"


def test_lock_pins_present():
    lock = Settings().lock
    assert len(lock["dependencies"]["character-skill-build"]["commit"]) == 40
    assert len(lock["dependencies"]["hyperframes"]["commit"]) == 40
    assert lock["hyperframes_cli"].count(".") == 2
    assert len(lock["kokoro"]["model"]["sha256"]) == 64
