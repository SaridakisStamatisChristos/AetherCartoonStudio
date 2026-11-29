"""Transactional publication of produced films (A3 / AC-03, AC-17, AC-18, INV-04).

outputs/<film>/
  CURRENT.json                  the ONLY authority for "the published film": {"generation": "generations/<id>", ...}
  generations/<id>/             immutable verified generations (film.mp4, film.srt?, film.jpg?, manifest.json,
                                verify.json, library.json, screenplay.json, scenes/<scene>/..., logs/)
  failed/<id>/                  candidates whose verification failed or whose production raised (never published)
  unverified/<id>/              --no-verify results (explicitly unverified, never published)
  .candidates/<id>/             work in progress; a crashed job leaves its candidate here for inspection

A job builds a private candidate, verifies it, renames the whole folder into generations/ (a single directory
rename) and then atomically replaces CURRENT.json (write temp + os.replace). Readers that follow CURRENT.json
always see one complete generation; the previous generation stays intact. Sidecars exist in a generation only
if that production made them (no stale film.srt / film.jpg from earlier runs). There is no multi-file atomic
rename claim: the pointer write is the commit point. Publication is serialized per output folder by the
output lock (locking.FileLock), so two jobs never interleave pointer updates.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import time
from pathlib import Path

from .config import AetherError
from .locking import FileLock
from .util import write_json

POINTER = "CURRENT.json"
SCHEMA = 1


def generation_id() -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{secrets.token_hex(3)}"


def output_lock(out_dir: Path, lock_root: Path, wait: float | None = None) -> FileLock:
    """Lock keyed by the normalised resolved output folder: two spellings of one folder share one lock."""
    norm = os.path.normcase(str(Path(out_dir).resolve()))
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()
    return FileLock(lock_root / f"output-{digest}.lock", wait=wait, what=f"output folder {out_dir}")


def new_candidate(out_dir: Path) -> tuple[str, Path]:
    gid = generation_id()
    cand = Path(out_dir) / ".candidates" / gid
    cand.mkdir(parents=True)
    return gid, cand


def settle(out_dir: Path, gid: str, cand: Path, state: str, film_sha: str | None = None) -> Path:
    """Move a finished candidate to generations/ (state 'verified', then commit the pointer), failed/ or unverified/."""
    sub = {"verified": "generations", "failed": "failed", "unverified": "unverified"}[state]
    dest = Path(out_dir) / sub / gid
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(cand, dest)
    if state == "verified":
        write_json(Path(out_dir) / POINTER, {"schema": SCHEMA, "generation": f"{sub}/{gid}", "film_sha256": film_sha,
                                             "published": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return dest


def resolve(path: Path) -> Path:
    """A film folder (follow CURRENT.json) or a generation folder (has manifest.json) -> the generation folder."""
    path = Path(path)
    pointer = path / POINTER
    if pointer.is_file():
        try:
            rec = json.loads(pointer.read_text(encoding="utf-8"))
            gen = (path / rec["generation"]).resolve()
        except (ValueError, KeyError, TypeError):
            raise AetherError(f"{pointer}: unreadable publication pointer") from None
        if not (gen / "manifest.json").is_file():
            raise AetherError(f"{pointer} points to {gen}, which has no manifest.json")
        return gen
    if (path / "manifest.json").is_file():
        return path
    raise AetherError(f"{path}: neither a published film folder ({POINTER}) nor a generation folder (manifest.json)")


def copy_scene_evidence(composition: Path, dest: Path, exclude: set[str] = frozenset()) -> None:
    """The whole compiled composition (page, rig runtime, cues, timings, source WAVs), copied so a generation
    verifies on any machine (AC-17) against its own source clips and runtime (A4). Byte-identical copies."""
    dest.mkdir(parents=True, exist_ok=True)
    for f in sorted(composition.rglob("*")):
        rel = f.relative_to(composition)
        if f.is_file() and rel.as_posix() not in exclude:
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest / rel)
