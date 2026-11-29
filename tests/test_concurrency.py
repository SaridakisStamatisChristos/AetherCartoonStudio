"""A3 fault matrix (fast part): locks across real processes, crash release, bounded waits, process-tree cleanup,
transactional publication. Isolated temp roots only; nothing touches the user's cache or outputs."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aethercartoon import cache, publish
from aethercartoon.config import AetherError
from aethercartoon.locking import FileLock, LockTimeout
from aethercartoon.util import StageTimeout, run

ROOT = Path(__file__).resolve().parent.parent


def _holder(lock: Path, hold: float, marker: Path) -> subprocess.Popen:
    code = (f"import sys,time; sys.path.insert(0, r'{ROOT}'); from aethercartoon.locking import FileLock\n"
            f"with FileLock(r'{lock}'):\n    open(r'{marker}', 'w').write('held'); time.sleep({hold})\n")
    p = subprocess.Popen([sys.executable, "-c", code])
    for _ in range(200):
        if marker.exists():
            return p
        time.sleep(0.05)
    p.kill()
    raise AssertionError("holder never acquired the lock")


def _alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def test_lock_serializes_processes_and_reports_holder(tmp_path):
    lock = tmp_path / "k.lock"
    p = _holder(lock, 2.0, tmp_path / "m")
    t = time.monotonic()
    with pytest.raises(LockTimeout, match=r"held by pid \d+ on \S+ since \d{4}-"):   # venv launcher: holder pid may be a child of p
        FileLock(lock, wait=0.5).acquire()
    assert time.monotonic() - t < 2.0                      # bounded wait
    with FileLock(lock, wait=10):                          # acquired once the holder releases
        assert time.monotonic() - t >= 1.5
    p.wait()


def test_lock_released_when_holder_crashes(tmp_path):
    lock = tmp_path / "k.lock"
    p = _holder(lock, 60, tmp_path / "m")
    p.kill()                                               # crash: no cleanup code runs
    p.wait()
    t = time.monotonic()
    with FileLock(lock, wait=5):
        pass
    assert time.monotonic() - t < 2, "OS did not release the dead holder's lock"
    assert lock.exists()                                   # nobody deleted the lock file


def test_same_output_through_two_spellings_shares_one_lock(tmp_path):
    out = tmp_path / "out" / "film"
    out.mkdir(parents=True)
    alias = tmp_path / "out" / "." / ".." / "out" / "film"
    a, b = publish.output_lock(out, tmp_path / "locks"), publish.output_lock(alias, tmp_path / "locks")
    assert a.path == b.path
    if os.name == "nt":
        assert publish.output_lock(Path(str(out).upper()), tmp_path / "locks").path == a.path


def test_timeout_kills_whole_process_tree(tmp_path):
    pidfile = tmp_path / "grandchild.pid"
    code = ("import subprocess, sys, time\n"
            f"g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
            f"open(r'{pidfile}', 'w').write(str(g.pid)); time.sleep(120)\n")
    t = time.monotonic()
    with pytest.raises(StageTimeout, match="exceeded its 2 s limit"):
        run([sys.executable, "-c", code], timeout=2, what="sleeper")
    assert time.monotonic() - t < 40
    gpid = int(pidfile.read_text())
    for _ in range(50):
        if not _alive(gpid):
            break
        time.sleep(0.1)
    assert not _alive(gpid), "grandchild survived the timeout"


def test_run_failure_has_bounded_tail_and_log(tmp_path):
    log = tmp_path / "x.log"
    code = "import sys; [print('line', i) for i in range(50000)]; sys.exit(3)"
    with pytest.raises(AetherError, match=r"failed \(exit 3\)") as info:
        run([sys.executable, "-c", code], log=log, what="noisy", tail=300)
    assert len(str(info.value)) < 600 and "line 49999" in str(info.value)
    assert "line 0" in log.read_text()                    # full output kept on disk


def test_failed_cache_publish_leaves_no_record(tmp_path, monkeypatch):
    store = cache.CacheStore(tmp_path, "parts", ".bin")
    f = tmp_path / "f.bin"
    f.write_bytes(b"x")
    monkeypatch.setattr(cache.os, "replace", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    with pytest.raises(OSError):
        store.publish("c" * 64, f, {})
    monkeypatch.undo()
    assert not store.record_path("c" * 64).exists() and store.lookup("c" * 64) is None


def _candidate(out: Path, film: bytes) -> tuple[str, Path]:
    gid, cand = publish.new_candidate(out)
    (cand / "film.mp4").write_bytes(film)
    (cand / "manifest.json").write_text("{}")
    return gid, cand


def test_publication_pointer_failed_and_unverified_never_replace_current(tmp_path):
    out = tmp_path / "film"
    g1, c1 = _candidate(out, b"one")
    first = publish.settle(out, g1, c1, "verified", "sha-one")
    assert publish.resolve(out) == first.resolve()
    g2, c2 = _candidate(out, b"two")
    failed = publish.settle(out, g2, c2, "failed")
    g3, c3 = _candidate(out, b"three")
    unverified = publish.settle(out, g3, c3, "unverified")
    assert publish.resolve(out) == first.resolve() and (first / "film.mp4").read_bytes() == b"one"
    assert failed.parent.name == "failed" and unverified.parent.name == "unverified"
    _candidate(out, b"crashed")                           # a crashed job's leftover candidate
    assert publish.resolve(out) == first.resolve()
    g4, c4 = _candidate(out, b"four")
    second = publish.settle(out, g4, c4, "verified", "sha-four")
    assert publish.resolve(out) == second.resolve() and first.is_dir()
    assert json.loads((out / "CURRENT.json").read_text())["film_sha256"] == "sha-four"


def test_resolve_rejects_dangling_pointer(tmp_path):
    out = tmp_path / "film"
    out.mkdir()
    (out / "CURRENT.json").write_text(json.dumps({"generation": "generations/nope"}))
    with pytest.raises(AetherError, match="no manifest.json"):
        publish.resolve(out)


@pytest.mark.parametrize("state,flags,code", [("verified", [], 0), ("failed", [], 2), ("unverified", ["--no-verify"], 0)])
def test_cli_produce_verifies_inside_pipeline_and_maps_exit_codes(monkeypatch, capsys, state, flags, code):
    import aethercartoon.pipeline as P
    from aethercartoon import cli

    seen = {}

    class FakeProducer:
        def __init__(self, s, **kw):
            seen.update(kw)

        def produce(self, plan, out):
            return {"published": {"state": state, "generation": "x", "dir": "x"}}

    monkeypatch.setattr(P, "Producer", FakeProducer)
    assert cli.main(["produce", str(ROOT / "examples/films/hello.screenplay.json"), *flags]) == code
    assert seen["verify"] is (not flags)
