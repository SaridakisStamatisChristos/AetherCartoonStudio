"""Stage instrumentation (A7): wall time, CPU time and memory of each production/verification stage.

Standard library only. What this process can measure exactly is recorded here:

  wall_s           perf_counter interval
  cpu_s            user+system CPU of the thread running the stage (time.thread_time)
  children_cpu_s   POSIX only: user+system CPU of child processes reaped during the stage (RUSAGE_CHILDREN delta;
                   includes grandchildren their parents reaped). None on Windows, where no stdlib counter exists.
  rss_mb           resident set of this process at the end of the stage
  peak_rss_mb      peak resident set of this process so far (Windows PeakWorkingSetSize, POSIX ru_maxrss): a stage
                   that raises it set a new process peak; it never decreases.

Whole process-tree figures (Node, Chrome, FFmpeg, ONNX threads) are measured from outside by the benchmark harness
(scripts/bench/bench.py), which samples the tree and attributes samples to these stages by their `t0`/`wall_s`.

Events are written to <generation>/logs/perf.json by `produce`, and appended as JSON lines to $AETHER_PERF when that
variable names a file (any command, including `verify`). Instrumentation never changes outputs.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_MB = 1024 * 1024


def _mem() -> tuple[float | None, float | None]:
    """(current RSS MB, peak RSS MB) of this process."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return None, None
            return c.WorkingSetSize / _MB, c.PeakWorkingSetSize / _MB
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak = peak / _MB if sys.platform == "darwin" else peak / 1024       # bytes on macOS, KiB on Linux
        cur = None
        try:
            with open("/proc/self/statm") as fh:
                cur = int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / _MB
        except OSError:
            pass
        return cur, peak
    except Exception:                                   # instrumentation must never break production
        return None, None


def available_mb() -> float | None:
    """System memory available to new processes now (Windows ullAvailPhys, Linux MemAvailable), in MB."""
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            return m.ullAvailPhys / _MB if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(m)) else None
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024
    except Exception:
        pass
    return None


def _children_cpu() -> float | None:
    if os.name == "nt":
        return None
    import resource

    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def _r(x, nd=3):
    return None if x is None else round(x, nd)


class Perf:
    """Collects stage events; `stage()` is re-entrant (nested stages are recorded with their parent's name) and
    thread-aware (each thread nests separately; events from other than the main thread carry `thread`)."""

    def __init__(self) -> None:
        self.events: list[dict] = []
        self._local = threading.local()

    @property
    def _stack(self) -> list[str]:
        if not hasattr(self._local, "stack"):
            self._local.stack = []
        return self._local.stack

    @contextmanager
    def stage(self, name: str, **attrs):
        rec = {"stage": name, **attrs}
        if self._stack:
            rec["parent"] = self._stack[-1]
        if threading.current_thread() is not threading.main_thread():
            rec["thread"] = threading.current_thread().name
        self._stack.append(name)
        t0, w0, c0, k0 = time.time(), time.perf_counter(), time.thread_time(), _children_cpu()
        try:
            yield rec
        except BaseException as exc:
            rec["error"] = type(exc).__name__
            raise
        finally:
            self._stack.pop()
            k1 = _children_cpu()
            rss, peak = _mem()
            rec.update(t0=round(t0, 3), wall_s=_r(time.perf_counter() - w0), cpu_s=_r(time.thread_time() - c0),
                       children_cpu_s=None if k0 is None or k1 is None else _r(k1 - k0), rss_mb=_r(rss, 1), peak_rss_mb=_r(peak, 1))
            self.events.append(rec)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        rss, peak = _mem()
        doc = {"schema": 1, "pid": os.getpid(), "platform": sys.platform, "python": sys.version.split()[0],
               "cpu_count": os.cpu_count(), "final_rss_mb": _r(rss, 1), "peak_rss_mb": _r(peak, 1), "events": self.events}
        path.write_text(json.dumps(doc, indent=1), encoding="utf-8")

    def flush_env(self) -> None:
        """Append events as JSON lines to $AETHER_PERF (used by the benchmark harness for every command)."""
        target = os.environ.get("AETHER_PERF")
        if not target or not self.events:
            return
        try:
            with open(target, "a", encoding="utf-8") as fh:
                for e in self.events:
                    fh.write(json.dumps({"pid": os.getpid(), **e}) + "\n")
        except OSError:
            pass


class _Null:
    """No-op recorder for callers that do not instrument (keeps call sites unconditional)."""

    events: list = []

    @contextmanager
    def stage(self, name: str, **attrs):
        yield {}


NULL = _Null()
