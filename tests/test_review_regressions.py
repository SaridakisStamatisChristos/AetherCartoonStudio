"""Post-A10 counterexamples; all mutable inputs belong to temporary roots."""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from aethercartoon import cache, cli, lipsync, provenance, tts
from aethercartoon.config import Settings
from aethercartoon.util import sha256_file

ROOT = Path(__file__).resolve().parent.parent
KEY = "e" * 64


def test_cache_reader_waits_for_record_commit(tmp_path, monkeypatch):
    """Pause a real publication after moving the payload but before committing its record."""
    writer = cache.CacheStore(tmp_path, "renders", ".bin")
    reader = cache.CacheStore(tmp_path, "renders", ".bin")
    source = tmp_path / "source.bin"
    source.write_bytes(b"complete validated object")
    digest = sha256_file(source)
    payload_ready, commit, reading = threading.Event(), threading.Event(), threading.Event()
    write_json = cache.write_json

    def paused_write(path, data):
        payload_ready.set()
        assert commit.wait(5), "test never released publication"
        write_json(path, data)

    def lookup():
        reading.set()
        return reader.lookup(KEY)

    monkeypatch.setattr(cache, "write_json", paused_write)
    with ThreadPoolExecutor(max_workers=2) as pool:
        publishing = pool.submit(writer.publish, KEY, source, {})
        try:
            assert payload_ready.wait(5)
            result = pool.submit(lookup)
            assert reading.wait(5)
            # A reader must not classify the in-flight, record-less object as corrupt.
            prematurely_finished = threading.Event()
            result.add_done_callback(lambda _: prematurely_finished.set())
            premature = prematurely_finished.wait(0.25)
        finally:
            commit.set()
        publishing.result(timeout=5)
        record = result.result(timeout=5)
    assert not premature, "reader accessed an uncommitted cache generation"
    assert record is not None and record["sha256"] == digest
    assert sha256_file(writer.path(KEY)) == digest
    assert not reader.events and not (tmp_path / "quarantine").exists()


@pytest.mark.parametrize("field,value", [("meta", None), ("meta", []), ("meta", "bad"), ("schema", True), ("bytes", True),
                                       ("inputs", []), ("sha256", None), ("sha256", "x" * 64)])
def test_malformed_cache_record_is_quarantined_and_recovers(tmp_path, field, value):
    store = cache.CacheStore(tmp_path, "parts", ".bin")
    source = tmp_path / "source.bin"
    source.write_bytes(b"x")
    store.publish(KEY, source, {})
    record = json.loads(store.record_path(KEY).read_text(encoding="utf-8"))
    record[field] = value
    store.record_path(KEY).write_text(json.dumps(record), encoding="utf-8")
    assert store.lookup(KEY) is None
    assert store.events[-1]["event"] == "quarantined"
    source.write_bytes(b"repaired")
    store.publish(KEY, source, {})
    assert store.lookup(KEY)["sha256"] == sha256_file(store.path(KEY))


@pytest.mark.parametrize("changed", ["model", "voices"])
def test_new_run_rehashes_tts_inputs_even_with_same_size_and_mtime(tmp_path, changed):
    settings = Settings(models_dir=tmp_path)
    settings.model_path.write_bytes(b"model1")
    settings.voices_path.write_bytes(b"voice1")
    before = provenance.tts_identity(settings)
    path = settings.model_path if changed == "model" else settings.voices_path
    st = path.stat()
    path.write_bytes(b"other2")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    after = provenance.tts_identity(settings)
    field = "model_sha256" if changed == "model" else "voices_sha256"
    assert after[field] == sha256_file(path) and after[field] != before[field]


@pytest.mark.parametrize("changed", ["exe", "res"])
def test_rhubarb_rehashes_same_size_same_mtime_runtime(tmp_path, changed):
    exe = tmp_path / "rhubarb"
    exe.write_bytes(b"executable1")
    (tmp_path / "res").mkdir()
    model = tmp_path / "res" / "model.bin"
    model.write_bytes(b"model1")
    before = lipsync.runtime_digest(exe)
    path = exe if changed == "exe" else model
    st = path.stat()
    path.write_bytes(b"x" * st.st_size)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert lipsync.runtime_digest(exe) != before


@pytest.mark.parametrize("field,value", [("duration_s", None), ("duration_s", 999.0), ("duration_s", float("nan")),
                                       ("channels", True), ("frames", None), ("sample_rate", "24000")])
def test_speech_cache_damaged_metadata_rebuilds(tmp_path, monkeypatch, field, value):
    import kokoro_fake

    kokoro_fake.install(monkeypatch)
    settings = Settings(models_dir=tmp_path, cache_dir=tmp_path / "cache")
    settings.model_path.write_bytes(b"model")
    settings.voices_path.write_bytes(b"voices")
    engine = tts.SpeechEngine(settings)
    clip = engine.speak("Hello.", "af_heart")
    rec = engine.store.record_path(clip.key)
    data = json.loads(rec.read_text(encoding="utf-8"))
    if value is None:
        del data["meta"][field]
    else:
        data["meta"][field] = value
    rec.write_text(json.dumps(data), encoding="utf-8")
    repaired = engine.speak("Hello.", "af_heart")
    assert not repaired.cached and repaired.duration == pytest.approx(1.0)
    assert engine.store.events[-1]["event"] == "quarantined"


def _paused_cache_writer(tmp_path):
    code = '''
import sys, time
from pathlib import Path
from aethercartoon import cache
root = Path(sys.argv[1])
store = cache.CacheStore(root, "renders", ".bin")
write_json = cache.write_json
def pause(path, record):
    (root / "ready").write_text("ready", encoding="utf-8")
    deadline = time.monotonic() + 15
    while not (root / "commit").exists():
        if time.monotonic() >= deadline:
            raise RuntimeError("test writer was never released")
        time.sleep(0.01)
    write_json(path, record)
cache.write_json = pause
source = root / "source.bin"
source.write_bytes(b"complete object")
store.publish("e" * 64, source, {})
'''
    proc = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 10
    while not (tmp_path / "ready").exists() and proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.01)
    if not (tmp_path / "ready").exists():
        proc.kill()
        out, err = proc.communicate(timeout=10)
        pytest.fail(f"writer never reached publication: {out} {err}")
    return proc


@pytest.mark.parametrize("crash", [False, True])
def test_cache_publication_other_process_commit_and_crash_recovery(tmp_path, crash):
    proc = _paused_cache_writer(tmp_path)
    store = cache.CacheStore(tmp_path, "renders", ".bin")
    try:
        if crash:
            proc.kill()
            proc.communicate(timeout=10)
            assert store.lookup(KEY) is None
            assert store.events[-1]["reason"] == "object without record"
            source = tmp_path / "repair.bin"
            source.write_bytes(b"repaired")
            store.publish(KEY, source, {})
            assert store.lookup(KEY)["sha256"] == sha256_file(store.path(KEY))
        else:
            reading = threading.Event()
            def lookup():
                reading.set()
                return store.lookup(KEY)
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(lookup)
                try:
                    assert reading.wait(5)
                    done = threading.Event()
                    result.add_done_callback(lambda _: done.set())
                    premature = done.wait(0.25)
                finally:
                    (tmp_path / "commit").touch()
                out, err = proc.communicate(timeout=10)
                assert proc.returncode == 0, (out, err)
                assert result.result(timeout=5) is not None
                assert not premature and not store.events
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate(timeout=10)


@pytest.mark.parametrize("command", ["produce", "batch"])
def test_required_unverified_result_is_a_cli_failure(monkeypatch, capsys, command):
    from aethercartoon import pipeline

    class UnverifiedProducer:
        def __init__(self, settings, **kwargs):
            assert kwargs["verify"]

        def produce(self, plan, out):
            return {"published": {"state": "unverified"}, "verification": {"status": "UNVERIFIED"}}

    monkeypatch.setattr(pipeline, "Producer", UnverifiedProducer)
    code = cli.main([command, str(ROOT / "examples/films/hello.screenplay.json")])
    assert code == (2 if command == "produce" else 1)
    assert "--no-verify result" not in capsys.readouterr().out
