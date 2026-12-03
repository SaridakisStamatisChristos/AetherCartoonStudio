"""Validated, content-addressed cache objects (A2 / AC-05).

An object is <stage>/<full 64-hex key><ext> plus <key>.json, its record:
  {"schema": 1, "stage", "key", "sha256", "bytes", "meta": {...}, "inputs": {...}}
The record is written LAST (after the object is validated and in place); an object without a valid record is
never trusted. A lookup recomputes the SHA-256 of the bytes and compares the record's full key, schema, size,
digest and (for media) the probed stream metadata. Anything inconsistent is moved to quarantine/ (never
deleted) and treated as a miss, so only the affected stage and its descendants are rebuilt.
Lookup, quarantine and payload/record publication share an innermost per-object process lock. A reader
cannot quarantine a writer's uncommitted payload. A crashed writer leaves an invalid entry to recover
on the next lookup. This protects cache transactions; it is not a lock on subsequent use of returned paths.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

from .config import AetherError
from .locking import FileLock
from .util import ffprobe, sha256_file, write_json

SCHEMA = 1
KEY_LEN = 64


class CacheStore:
    def __init__(self, root: Path, stage: str, ext: str):
        self.root, self.stage, self.ext = Path(root), stage, ext
        self.dir = self.root / stage
        self.events: list[dict] = []

    def path(self, key: str) -> Path:
        if len(key) != KEY_LEN or any(c not in "0123456789abcdef" for c in key):
            raise AetherError(f"cache {self.stage}: invalid key {key!r} (full 64-hex SHA-256 expected)")
        return self.dir / f"{key}{self.ext}"

    def record_path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def _record_lock(self, key: str) -> FileLock:
        self.path(key)  # validate before using the key in a lock path
        return FileLock(self.root / "locks" / f"cacheio-{self.stage}-{key}.lock",
                        what=f"cache record {self.stage} {key[:10]}")

    def quarantine(self, key: str, reason: str) -> None:
        with self._record_lock(key):
            self._quarantine_locked(key, reason)

    def _quarantine_locked(self, key: str, reason: str) -> None:
        qdir = self.root / "quarantine" / self.stage
        qdir.mkdir(parents=True, exist_ok=True)
        stamp = f"{time.strftime('%Y%m%d-%H%M%S')}.{time.monotonic_ns()}"
        for p in (self.path(key), self.record_path(key)):
            if p.exists():
                shutil.move(str(p), str(qdir / f"{p.name}.{stamp}.{os.getpid()}"))
        self.events.append({"stage": self.stage, "key": key, "event": "quarantined", "reason": reason})

    def lookup(self, key: str, check_meta: Callable[[Path, dict], str | None] | None = None) -> dict | None:
        # Stage callers can perform optimistic lookups before taking the (long-lived) build lock.
        # This short-lived lock excludes payload/record replacement and quarantine, including across processes.
        with self._record_lock(key):
            return self._lookup_locked(key, check_meta)

    def _lookup_locked(self, key: str, check_meta: Callable[[Path, dict], str | None] | None) -> dict | None:
        obj, rec_path = self.path(key), self.record_path(key)
        if not obj.exists() and not rec_path.exists():
            return None
        if not obj.exists() or not rec_path.exists():
            self._quarantine_locked(key, "object without record" if obj.exists() else "record without object")
            return None
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError, OSError):
            self._quarantine_locked(key, "unreadable record")
            return None
        problems = []
        if not isinstance(rec, dict) or type(rec.get("schema")) is not int or rec["schema"] != SCHEMA or rec.get("stage") != self.stage:
            problems.append("schema/stage mismatch")
        elif rec.get("key") != key:
            problems.append("record key differs from requested full key (collision or tampering)")
        elif (type(rec.get("bytes")) is not int or rec["bytes"] < 0
              or not isinstance(rec.get("sha256"), str) or len(rec["sha256"]) != KEY_LEN
              or any(c not in "0123456789abcdef" for c in rec["sha256"])
              or not isinstance(rec.get("meta"), dict) or not isinstance(rec.get("inputs"), dict)):
            problems.append("invalid record types or digest")
        elif obj.stat().st_size != rec.get("bytes"):
            problems.append(f"size {obj.stat().st_size} != recorded {rec.get('bytes')}")
        elif sha256_file(obj) != rec.get("sha256"):
            problems.append("content digest mismatch")
        elif check_meta:
            msg = check_meta(obj, rec.get("meta", {}))
            if msg:
                problems.append(msg)
        if problems:
            self._quarantine_locked(key, "; ".join(problems))
            return None
        return rec

    def publish(self, key: str, tmp: Path, meta: dict, inputs: dict | None = None) -> dict:
        """Move a validated temporary object into place, then write its record."""
        with self._record_lock(key):
            return self._publish_locked(key, tmp, meta, inputs)

    def _publish_locked(self, key: str, tmp: Path, meta: dict, inputs: dict | None) -> dict:
        obj = self.path(key)
        obj.parent.mkdir(parents=True, exist_ok=True)
        rec = {"schema": SCHEMA, "stage": self.stage, "key": key, "sha256": sha256_file(tmp), "bytes": Path(tmp).stat().st_size,
               "meta": meta, "inputs": inputs or {}, "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if self.record_path(key).exists():
            self.record_path(key).unlink()          # never leave an old record describing new bytes
        os.replace(tmp, obj)
        write_json(self.record_path(key), rec)
        return rec


# ---- validators -------------------------------------------------------------------------------- #
def full_decode_ok(path: Path) -> str | None:
    p = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return None if p.returncode == 0 else f"decode failed: {p.stderr.strip()[-200:]}"


def media_meta(path: Path) -> dict:
    info = ffprobe(path)
    return {"duration": round(info["duration"], 3), "video": info["video"], "audio": info["audio"]}


def validate_media(path: Path, *, need_audio: bool, width: int | None = None, height: int | None = None, fps: int | None = None) -> dict:
    """Full validation before publication: complete decode + expected streams. Raises AetherError."""
    err = full_decode_ok(path)
    if err:
        raise AetherError(f"{path.name}: {err}")
    meta = media_meta(path)
    v = meta["video"]
    if not v or not v.get("frames"):
        raise AetherError(f"{path.name}: no video frames")
    if need_audio and not meta["audio"]:
        raise AetherError(f"{path.name}: expected an audio stream")
    if width and (v["width"], v["height"]) != (width, height):
        raise AetherError(f"{path.name}: {v['width']}x{v['height']} != expected {width}x{height}")
    if fps:
        num, den = map(int, v["fps"].split("/"))
        if abs(num / den - fps) > 1e-6:
            raise AetherError(f"{path.name}: fps {v['fps']} != expected {fps}")
    return meta


def media_meta_unchanged(path: Path, recorded: dict) -> str | None:
    """Cache-hit check (digest already matched): stream metadata must still be what was validated."""
    try:
        now = media_meta(path)
    except AetherError as exc:
        return str(exc)
    return None if now == recorded else "stream metadata differs from the validated record"


def validate_wav(path: Path, expect: dict | None = None) -> dict:
    import numpy as np
    import soundfile as sf

    try:
        info = sf.info(str(path))
        data, rate = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception as exc:  # noqa: BLE001 - libsndfile raises various types
        raise AetherError(f"{path.name}: unreadable WAV ({exc})") from None
    frames = data.shape[0]
    if frames == 0 or frames != info.frames:
        raise AetherError(f"{path.name}: sample count {frames} inconsistent with header {info.frames}")
    if not np.all(np.isfinite(data)) or float(np.max(np.abs(data))) < 1e-3:
        raise AetherError(f"{path.name}: non-finite or silent audio")
    meta = {"sample_rate": int(rate), "channels": int(info.channels), "frames": int(frames), "duration_s": round(frames / rate, 6)}
    if expect is not None:
        for k in ("sample_rate", "channels", "frames"):
            if k in expect and expect[k] != meta[k]:
                raise AetherError(f"{path.name}: {k} {meta[k]} != recorded {expect[k]}")
    return meta
