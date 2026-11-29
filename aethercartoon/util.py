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


_FILE_HASHES: dict[tuple[str, float, int], str] = {}


def sha256_file(path: os.PathLike | str) -> str:
    p = Path(path)
    st = p.stat()
    key = (str(p.resolve()), st.st_mtime, st.st_size)
    if key not in _FILE_HASHES:
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        _FILE_HASHES[key] = h.hexdigest()
    return _FILE_HASHES[key]


def stable_hash(obj) -> str:
    """Hash of a JSON-serialisable object, independent of key order."""
    return sha256_bytes(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def write_json(path: os.PathLike | str, data) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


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


def run(cmd, *, cwd=None, env=None, log: Path | None = None, what: str = "", tail: int = 1500) -> subprocess.CompletedProcess:
    """Run a command; keep the full output in `log`; raise AetherError with a bounded tail on failure."""
    started = time.perf_counter()
    proc = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    elapsed = time.perf_counter() - started
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(f"$ {' '.join(map(str, cmd))}\n# cwd={cwd} exit={proc.returncode} {elapsed:.1f}s\n{proc.stdout}\n{proc.stderr}\n")
    if proc.returncode != 0:
        out = (proc.stdout + "\n" + proc.stderr).strip()
        raise AetherError(f"{what or cmd[0]} failed (exit {proc.returncode}){f'; full log: {log}' if log else ''}\n{out[-tail:]}")
    proc.elapsed = elapsed  # type: ignore[attr-defined]
    return proc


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
