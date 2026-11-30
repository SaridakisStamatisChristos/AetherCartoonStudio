"""Pinned, project-local FFmpeg (A6, NEW-A5-07).

v0.1 used whatever FFmpeg was on PATH (winget/choco latest on Windows, Ubuntu apt 6.1.1 on Linux CI), so the encoder
and filter implementations behind every normalize/assemble step differed per machine; on Linux CI the A5 audio-mix
margin was 2-3.7 dB against 15-22 dB on Windows.

`aether install-ffmpeg` (run by install.ps1 / provision-linux.sh) downloads the pinned build for this platform, checks
the archive's size and SHA-256 (published by the upstream release, recorded in aether.lock.json) BEFORE extracting,
extracts only bin/ffmpeg, bin/ffprobe and the licence, records the binaries' digests in a stamp and moves the folder
into place atomically: tools/ffmpeg/<version>-<platform>/. config.ensure_tool_path() puts that bin/ first on PATH, so
every stage and child process uses it. A system FFmpeg keeps working (it is never replaced or removed); doctor reports
whether the pinned build is the one in use. Production never downloads it.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tarfile
import time
import zipfile
from pathlib import Path, PurePosixPath

from .config import AetherError, Settings, pinned_ffmpeg_bin, platform_tag
from .util import sha256_file

STAMP = ".aether-ffmpeg.json"


def spec(s: Settings) -> dict:
    return s.lock["ffmpeg"]


def _exe(name: str, tag: str) -> str:
    return f"{name}.exe" if tag.startswith("windows") else name


def identity(s: Settings, *, full: bool = True) -> dict:
    """{pinned: bool, problem, dir, version, binaries: {ffmpeg: sha256, ffprobe: sha256}}. Never downloads."""
    tag = platform_tag()
    out = {"pinned": False, "problem": None, "version": spec(s)["version"], "platform": tag}
    pin = spec(s)["platforms"].get(tag or "")
    if pin is None:
        out["problem"] = f"no pinned FFmpeg build for {sys.platform}/{platform.machine()}"
        return out
    bindir = pinned_ffmpeg_bin(s.root, s.lock)
    out["dir"] = str(bindir.parent) if bindir else None
    try:
        rec = json.loads((bindir.parent / STAMP).read_text(encoding="utf-8")) if bindir else None
    except (OSError, ValueError):
        rec = None
    if rec is None:
        out["problem"] = "pinned FFmpeg not installed: run `aether install-ffmpeg` (online once)"
        return out
    out["binaries"] = rec["binaries"]
    if rec.get("archive_sha256") != pin["archive_sha256"]:
        out["problem"] = "installed from a different archive than aether.lock.json pins"
        return out
    if full:
        for name, digest in rec["binaries"].items():
            p = bindir / _exe(name, tag)
            if not p.is_file() or sha256_file(p) != digest:
                out["problem"] = f"{p} changed since provisioning"
                return out
    out["pinned"] = True
    return out


def _download(url: str, dest: Path) -> None:
    import urllib.request

    with urllib.request.urlopen(url, timeout=300) as r, open(dest, "wb") as f:      # noqa: S310 (pinned https URL)
        shutil.copyfileobj(r, f, 1 << 20)


def _wanted(name: str, root: str, tag: str) -> str | None:
    """Archive member -> relative destination, only for <root>/bin/ffmpeg|ffprobe and <root>/LICENSE*; no traversal."""
    p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != root:
        return None
    rel = PurePosixPath(*p.parts[1:])
    if rel.as_posix() in (f"bin/{_exe('ffmpeg', tag)}", f"bin/{_exe('ffprobe', tag)}"):
        return rel.as_posix()
    if len(rel.parts) == 1 and rel.name.upper().startswith("LICENSE"):
        return rel.as_posix()
    return None


def install(s: Settings, *, from_archive: Path | None = None, tag: str | None = None, log=print) -> Path:
    tag = tag or platform_tag()
    pin = spec(s)["platforms"].get(tag or "")
    if pin is None:
        raise AetherError(f"no pinned FFmpeg build for {sys.platform}/{platform.machine()} (pinned: {sorted(spec(s)['platforms'])}); "
                          "install FFmpeg >= the lock's requirements yourself")
    cur = identity(s) if tag == platform_tag() else {"pinned": False}
    if cur["pinned"]:
        log(f"FFmpeg {spec(s)['version']} ({tag}) already installed and verified: {cur['dir']}")
        return Path(cur["dir"]) / "bin"
    dest = s.root / "tools" / "ffmpeg" / f"{spec(s)['version']}-{tag}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    nonce = f"{os.getpid()}-{time.monotonic_ns()}"
    tmp = dest.parent / f".download-{nonce}"
    work = dest.parent / f".extract-{nonce}"
    try:
        if from_archive is None:
            if s.offline:
                raise AetherError("install-ffmpeg needs the network (or --from-archive FILE); refusing in offline mode")
            log(f"downloading {pin['url']} ({pin['bytes'] / 1e6:.1f} MB)")
            _download(pin["url"], tmp)
            archive = tmp
        else:
            archive = Path(from_archive)
        h = hashlib.sha256()
        with open(archive, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        size = archive.stat().st_size
        if h.hexdigest() != pin["archive_sha256"] or size != pin["bytes"]:
            raise AetherError(f"FFmpeg archive digest mismatch: sha256 {h.hexdigest()[:16]}… / {size} bytes, pinned "
                              f"{pin['archive_sha256'][:16]}… / {pin['bytes']} bytes. Nothing was installed.")
        work.mkdir()
        if pin["format"] == "zip":
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    rel = _wanted(info.filename, pin["archive_root"], tag)
                    if rel and not info.is_dir():
                        (work / rel).parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as src, open(work / rel, "wb") as dst:
                            shutil.copyfileobj(src, dst)
        elif pin["format"] == "tar.xz":
            with tarfile.open(archive, "r:xz") as t:
                for m in t.getmembers():
                    rel = _wanted(m.name, pin["archive_root"], tag)
                    if rel and m.isfile():
                        (work / rel).parent.mkdir(parents=True, exist_ok=True)
                        with t.extractfile(m) as src, open(work / rel, "wb") as dst:
                            shutil.copyfileobj(src, dst)
        else:
            raise AetherError(f"unsupported archive format {pin['format']!r}")
        binaries = {}
        for name in ("ffmpeg", "ffprobe"):
            p = work / "bin" / _exe(name, tag)
            if not p.is_file():
                raise AetherError(f"FFmpeg archive has no {pin['archive_root']}/bin/{p.name}. Nothing was installed.")
            if os.name == "posix":
                p.chmod(0o755)
            binaries[name] = sha256_file(p)
        (work / STAMP).write_text(json.dumps({"version": spec(s)["version"], "platform": tag, "url": pin["url"],
                                              "archive_sha256": pin["archive_sha256"], "binaries": binaries,
                                              "installed": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2) + "\n",
                                  encoding="utf-8")
        if dest.exists():
            old = dest.with_name(f"{dest.name}.old-{nonce}")
            dest.rename(old)
            shutil.rmtree(old, ignore_errors=True)
        os.replace(work, dest)
        log(f"FFmpeg {spec(s)['version']} ({tag}) installed and verified: {dest}")
        return dest / "bin"
    finally:
        tmp.unlink(missing_ok=True)
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
