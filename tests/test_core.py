"""Unit tests: hashing, SRT stamps, speech validation and cache behaviour (Kokoro replaced by a fake)."""
import json
import sys
import types
from pathlib import Path

import kokoro_fake
import numpy as np
import pytest
from kokoro_fake import FakeKokoro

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
    kokoro_fake.install(monkeypatch)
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
    kokoro_fake.install(monkeypatch, SilentKokoro)
    with pytest.raises(AetherError, match="silence"):
        engine.speak("Quiet", "af_heart")


def test_speech_is_independent_of_order_and_process(tmp_path, monkeypatch):
    """NEW-A5-06: one session's random stream made a line's audio depend on what was spoken before (and on the
    process seed). Each synthesis must run on a freshly seeded session."""
    def synth(cache, texts):
        models = tmp_path / "models"
        models.mkdir(exist_ok=True)
        (models / "kokoro-v1.0.onnx").write_bytes(b"model")
        (models / "voices-v1.0.bin").write_bytes(b"voices")
        eng = tts.SpeechEngine(Settings(models_dir=models, cache_dir=tmp_path / cache))
        return [eng.speak(t, "af_heart").path.read_bytes() for t in texts]

    kokoro_fake.install(monkeypatch)
    alone = synth("c1", ["Same line."])[0]
    kokoro_fake.install(monkeypatch)                          # a "new process": global seed state reset
    after_other = synth("c2", ["Another line first.", "Same line."])[1]
    assert alone == after_other
    assert kokoro_fake.FakeSession.built == 2 and kokoro_fake.ORT.seeds_set == 2 and kokoro_fake.ORT.seed == tts.SEED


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


def test_voices_are_listed_without_loading_the_model(tmp_path, monkeypatch):
    """A7: preflight of a fully cached production must not start an ONNX session (~400 MB, ~3 s)."""
    import numpy as np

    models = tmp_path / "models"
    models.mkdir()
    (models / "kokoro-v1.0.onnx").write_bytes(b"model")
    np.savez(models / "voices.npz", bm_george=np.zeros(3), af_heart=np.zeros(3))
    (models / "voices.npz").replace(models / "voices-v1.0.bin")
    kokoro_fake.install(monkeypatch)
    eng = tts.SpeechEngine(Settings(models_dir=models, cache_dir=tmp_path / "cache"))
    assert eng.voices() == ["af_heart", "bm_george"] and eng._kokoro is None and kokoro_fake.FakeSession.built == 0



def test_relative_root_settings_are_made_absolute(tmp_path, monkeypatch):
    r"""A9 / NEW-A9-02: relative AETHER_BUILD / AETHER_CACHE / AETHER_OUTPUT (bench.py --work, any user setting) made
    every compile fail: the upstream compiler runs in another working directory and got a relative scene.json path
    ("scene: no such file: reports\...\scene.json"). Roots are resolved against the working directory at start-up."""
    from aethercartoon.config import Settings

    monkeypatch.chdir(tmp_path)
    for k in ("AETHER_BUILD", "AETHER_CACHE", "AETHER_OUTPUT", "AETHER_LIBRARY", "AETHER_MODELS", "AETHER_CHAR_ROOT"):
        monkeypatch.setenv(k, f"rel/{k.lower()}")
    monkeypatch.setenv("AETHER_ASSET_ROOTS", "rel/assets")
    s = Settings()
    for f in ("build_dir", "cache_dir", "output_dir", "library_dir", "models_dir", "char_root"):
        p = getattr(s, f)
        assert p.is_absolute() and p == tmp_path / "rel" / f"aether_{ {'build_dir': 'build', 'cache_dir': 'cache', 'output_dir': 'output', 'library_dir': 'library', 'models_dir': 'models', 'char_root': 'char_root'}[f]}", (f, p)
    assert s.asset_roots == [tmp_path / "rel" / "assets"]


def test_portable_rewrites_local_paths_only(tmp_path):
    """A10 / SEC-3: published JSON is made portable; strings that are not local paths are untouched."""
    from aethercartoon.util import portable

    gen, proj, home = tmp_path / "proj" / "out" / "gen", tmp_path / "proj", tmp_path
    data = {"film": str(gen / "film.mp4"), "renderer": {"dir": str(proj / "tools" / "hf")}, "other": str(home / "x" / "y"),
            "list": [str(gen)], "plain": "film.mp4", "url": "https://example.invalid/a", "n": 3}
    out = portable(data, [(gen, ""), (proj, "<project>"), (home, "~")])
    assert out == {"film": "film.mp4", "renderer": {"dir": "<project>/tools/hf"}, "other": "~/x/y", "list": ["."],
                   "plain": "film.mp4", "url": "https://example.invalid/a", "n": 3}
    assert data["film"] == str(gen / "film.mp4")                     # the input is not modified
