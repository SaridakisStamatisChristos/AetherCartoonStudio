"""Small shared helpers: hashing, atomic writes, subprocess runs with bounded logs, ffprobe."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .config import AetherError


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: os.PathLike | str) -> str:
    """Digest of the bytes on disk now. Deliberately not memoised by (path, mtime, size): a same-size,
    same-mtime rewrite must change the digest (A2 / AC-05)."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_hash(obj) -> str:
    """Hash of a JSON-serialisable object, independent of key order."""
    return sha256_bytes(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def write_json(path: os.PathLike | str, data) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def portable(obj, bases: list[tuple[os.PathLike | str, str]]):
    """Copy of a JSON-like object whose strings no longer carry local absolute paths (A10 / SEC-3: published
    manifests and reports included the OS user name). A string equal to, or under, one of ``bases`` (first match wins;
    case-insensitive on Windows) is rewritten to ``label`` + the relative POSIX path; an empty label gives a bare
    relative path (paths inside a generation folder). Other strings are unchanged."""
    norm = [(os.path.normcase(os.path.abspath(b)).rstrip("\\/"), lab) for b, lab in bases]

    def fix(v):
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, str) and len(v) > 2 and (os.path.isabs(v) or v[1:3] in (":\\", ":/")):
            n = os.path.normcase(v)
            for b, lab in norm:
                if n == b or n.startswith(b + os.sep) or n.startswith(b + "/"):
                    rel = v[len(b):].lstrip("\\/").replace("\\", "/")
                    return (lab + "/" + rel if rel else lab) if lab else (rel or ".")
        return v
    return fix(obj)


def read_json(path: os.PathLike | str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def link_or_copy(src: os.PathLike | str, dst: os.PathLike | str) -> None:
    """Place a cached file into a work folder (hard link when possible, else copy)."""
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


TIMEOUT_SCALE = float(os.environ.get("AETHER_TIMEOUT_SCALE", "1"))
OUTPUT_CAP = 1 << 20      # bytes of child output kept in memory (the rest stays in the log file)


class StageTimeout(AetherError):
    pass


def kill_tree(proc: subprocess.Popen) -> None:
    """Terminate a child and all of its descendants (never unrelated processes)."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        import signal

        try:
            os.killpg(proc.pid, signal.SIGKILL)       # child was started in its own session/process group
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()


PHASE_MARK = b"@hf-progress"
PHASE_NOTES = 12             # header lines kept per run (renderer settings: workers, GPU mode, CRF)


def _pump(stream, out, phases: list, guard) -> None:
    """Copy child output to `out` line by line, time-stamping renderer phase changes (A7). Memory: one line."""
    import re

    last, notes, workers = None, 0, None
    for raw in iter(lambda: stream.readline(1 << 16), b""):
        with guard["lock"]:
            if guard["stop"]:
                return
            out.write(raw)
        if PHASE_MARK in raw:
            m = re.search(rb'"code"\s*:\s*"([A-Za-z0-9_]+)"', raw)
            code = m.group(1).decode() if m else None
            if code and code != last:
                phases.append({"code": code, "t": round(time.time(), 3)})
                last = code
        elif b"%" in raw:                                  # progress-bar line: only the capture worker count, once
            m = None if workers else re.search(rb"\((\d+) workers?\)", raw)
            if m:
                workers = int(m.group(1))
                phases.append({"workers": workers, "t": round(time.time(), 3)})
        elif notes < PHASE_NOTES and (b"workers" in raw or b"GPU" in raw or b"CRF" in raw):
            phases.append({"note": raw.decode("utf-8", errors="replace").strip()[:200], "t": round(time.time(), 3)})
            notes += 1


def run(cmd, *, cwd=None, env=None, log: Path | None = None, what: str = "", tail: int = 1500,
        timeout: float | None = None, phases: list | None = None) -> subprocess.CompletedProcess:
    """Run a supervised command (A3 / AC-14): output streams to a file (bounded memory), an optional timeout
    (scaled by AETHER_TIMEOUT_SCALE) and any interruption kill the whole child process tree. Raises AetherError
    with a bounded tail on failure.

    `phases` (A7): a list that receives time-stamped renderer phase changes (`@hf-progress` codes) and settings
    lines; output then passes through a reader thread instead of going straight to the file (same file, same tail)."""
    import tempfile
    import threading

    started = time.perf_counter()
    args = [str(c) for c in cmd]
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with tempfile.TemporaryFile() as out:
        reader, guard = None, {"lock": threading.Lock(), "stop": False}
        if phases is None:
            proc = subprocess.Popen(args, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
        else:
            proc = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
            reader = threading.Thread(target=_pump, args=(proc.stdout, out, phases, guard), daemon=True)
            reader.start()
        limit = None if timeout is None else timeout * TIMEOUT_SCALE
        try:
            code = proc.wait(timeout=limit)
            timed_out = False
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            code, timed_out = proc.returncode, True
        except BaseException:
            kill_tree(proc)                           # Ctrl+C / errors: never leave renderers or browsers behind
            raise
        finally:
            if reader is not None:
                reader.join(timeout=30)               # a grandchild holding the pipe open must not hang us
                with guard["lock"]:
                    guard["stop"] = True
                if not reader.is_alive():
                    proc.stdout.close()
        size = out.seek(0, 2)
        out.seek(max(0, size - OUTPUT_CAP))
        text = out.read().decode("utf-8", errors="replace")
        if log:
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "ab") as fh:
                header = f"$ {' '.join(args)}\n# cwd={cwd} exit={code} {time.perf_counter() - started:.1f}s{' TIMEOUT' if timed_out else ''}\n"
                fh.write(header.encode("utf-8"))
                out.seek(0)
                shutil.copyfileobj(out, fh)
                fh.write(b"\n")
    where = f"; full log: {log}" if log else ""
    if timed_out:
        raise StageTimeout(f"{what or args[0]} exceeded its {limit:.0f} s limit and was stopped (process tree killed){where}\n{text.strip()[-tail:]}")
    if code != 0:
        raise AetherError(f"{what or args[0]} failed (exit {code}){where}\n{text.strip()[-tail:]}")
    return subprocess.CompletedProcess(args, code, stdout=text, stderr="")


def ffprobe(path: os.PathLike | str) -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AetherError(f"ffprobe cannot read {path}: {proc.stderr.strip()[-300:]}")
    data = json.loads(proc.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {
        "duration": float(data["format"].get("duration", 0.0)),
        "video": video and {"width": video["width"], "height": video["height"], "fps": video.get("r_frame_rate"), "frames": int(video.get("nb_frames") or 0), "codec": video["codec_name"]},
        "audio": audio and {"codec": audio["codec_name"], "sample_rate": int(audio["sample_rate"]), "channels": audio["channels"]},
    }


def media_ok(path: os.PathLike | str) -> bool:
    """True when the file exists and ffprobe reads a video stream (used to trust cached renders)."""
    try:
        return Path(path).is_file() and ffprobe(path)["video"] is not None
    except AetherError:
        return False


def srt_stamp(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
