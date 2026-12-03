"""Process-safe per-key locks (A3 / AC-03).

An OS advisory lock on a lock file: msvcrt.locking on Windows, fcntl.flock on POSIX. The operating system
releases it when the holder exits or crashes, so a "stale" lock can never block forever and no process ever
deletes a lock it does not hold. Waits are bounded and report who holds the lock (pid/host/started, written
into the file by the holder). Guarantees hold on a local filesystem; network filesystems are unsupported.

Ordering rule (deadlock freedom): a job holds at most one STAGE lock at a time, and may hold the OUTPUT
lock of its film while taking stage locks; nothing takes an output lock while holding a stage lock.
CacheStore's short-lived cacheio lock is innermost: lookup/publication/quarantine never acquire a stage
or output lock. Metadata-validator callbacks must follow the same rule and must not re-enter CacheStore.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path

from .config import AetherError

DEFAULT_WAIT = float(os.environ.get("AETHER_LOCK_WAIT", "7200"))
LOCK_OFFSET = 1 << 30          # Windows region locks are mandatory: lock a byte past the holder info


class LockTimeout(AetherError):
    pass


class FileLock:
    def __init__(self, path: Path, *, wait: float | None = None, what: str = ""):
        self.path = Path(path)
        self.wait = DEFAULT_WAIT if wait is None else wait
        self.what = what or self.path.name
        self.fh = None

    def _try(self) -> bool:
        if sys.platform == "win32":
            import msvcrt

            try:
                self.fh.seek(LOCK_OFFSET)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                return True
            except OSError:
                return False
        import fcntl

        try:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def holder(self) -> str:
        try:
            info = json.loads(self.path.read_text(encoding="utf-8") or "{}")
            return f"pid {info.get('pid')} on {info.get('host')} since {info.get('since')}"
        except (OSError, ValueError):
            return "unknown holder"

    def acquire(self) -> "FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+b")
        deadline, announced = time.monotonic() + self.wait, False
        while not self._try():
            if time.monotonic() >= deadline:
                self.fh.close()
                self.fh = None
                raise LockTimeout(f"timed out after {self.wait:.0f} s waiting for {self.what} (held by {self.holder()}); "
                                  "another job is producing the same output — retry later or raise AETHER_LOCK_WAIT")
            if not announced:
                print(f"    waiting for {self.what} (held by {self.holder()}) ...", flush=True)
                announced = True
            time.sleep(0.2)
        # Holder info at the start of the file (the locked byte is far past it, so waiters can read it).
        self.fh.seek(0)
        self.fh.truncate()
        self.fh.write(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "since": time.strftime("%Y-%m-%dT%H:%M:%S")}).encode())
        self.fh.flush()
        return self

    def release(self) -> None:
        if not self.fh:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                self.fh.seek(LOCK_OFFSET)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            self.fh.close()
            self.fh = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
