"""A6 / NEW-A5-07: pinned project-local FFmpeg. Archive digest checked before extraction, only the needed members
extracted (no traversal), binaries stamped, tampering detected, PATH prefers the pinned build. Network-free."""
import hashlib
import io
import json
import os
import tarfile
import zipfile
from pathlib import Path

import pytest

from aethercartoon import config, ffmpeg_tool
from aethercartoon.config import AetherError, Settings

MEMBERS = {"bin/ffmpeg": b"ffmpeg-binary", "bin/ffprobe": b"ffprobe-binary", "LICENSE": b"GPL", "doc/manual.html": b"<html>"}


def _archive(path: Path, fmt: str, root: str, tag: str, extra: dict | None = None) -> Path:
    files = {(f"{k}.exe" if tag.startswith("windows") and k.startswith("bin/") else k): v for k, v in MEMBERS.items()}
    entries = {f"{root}/{k}": v for k, v in files.items()} | (extra or {})
    if fmt == "zip":
        with zipfile.ZipFile(path, "w") as z:
            for name, data in entries.items():
                z.writestr(name, data)
    else:
        with tarfile.open(path, "w:xz") as t:
            for name, data in entries.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
    return path


def _settings(tmp_path, archive: Path, fmt: str, root: str, tag: str) -> Settings:
    s = Settings(root=tmp_path / "repo")
    (s.root / "tools").mkdir(parents=True)
    pin = {"url": "https://example.invalid/ffmpeg", "bytes": archive.stat().st_size, "format": fmt, "archive_root": root,
           "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}
    s.lock = {**s.lock, "ffmpeg": {**s.lock["ffmpeg"], "platforms": {tag: pin}}}
    return s


@pytest.mark.parametrize("fmt,tag", [("zip", "windows-x64"), ("tar.xz", "linux-x64")])
def test_install_from_archive_extracts_only_what_is_needed(tmp_path, fmt, tag, monkeypatch):
    root = "ffmpeg-x"
    arc = _archive(tmp_path / f"a.{fmt}", fmt, root, tag, extra={"../evil": b"x", f"{root}/../../evil2": b"x", "/abs": b"x"})
    s = _settings(tmp_path, arc, fmt, root, tag)
    bindir = ffmpeg_tool.install(s, from_archive=arc, tag=tag, log=lambda *_: None)
    dest = bindir.parent
    got = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
    exe = ".exe" if tag.startswith("windows") else ""
    assert got == sorted([ffmpeg_tool.STAMP, "LICENSE", f"bin/ffmpeg{exe}", f"bin/ffprobe{exe}"])
    assert not (tmp_path / "evil").exists() and not (s.root / "evil2").exists()
    stamp = json.loads((dest / ffmpeg_tool.STAMP).read_text())
    assert stamp["binaries"]["ffmpeg"] == hashlib.sha256(b"ffmpeg-binary").hexdigest()


def test_wrong_archive_installs_nothing(tmp_path):
    arc = _archive(tmp_path / "a.zip", "zip", "r", "windows-x64")
    s = _settings(tmp_path, arc, "zip", "r", "windows-x64")
    s.lock["ffmpeg"]["platforms"]["windows-x64"]["archive_sha256"] = "0" * 64
    with pytest.raises(AetherError, match="digest mismatch.*Nothing was installed"):
        ffmpeg_tool.install(s, from_archive=arc, tag="windows-x64", log=lambda *_: None)
    assert not (s.root / "tools" / "ffmpeg" / f"{s.lock['ffmpeg']['version']}-windows-x64").exists()
    assert [p.name for p in (s.root / "tools" / "ffmpeg").iterdir()] == []


def test_offline_never_downloads(tmp_path):
    arc = _archive(tmp_path / "a.zip", "zip", "r", "windows-x64")
    s = _settings(tmp_path, arc, "zip", "r", "windows-x64")
    s.offline = True
    with pytest.raises(AetherError, match="needs the network"):
        ffmpeg_tool.install(s, tag="windows-x64", log=lambda *_: None)


def test_identity_detects_tampering_and_path_prefers_pinned(tmp_path, monkeypatch):
    tag = config.platform_tag()
    if tag is None:
        pytest.skip("no pinned FFmpeg for this machine architecture")
    fmt = "zip" if tag.startswith("windows") else "tar.xz"
    arc = _archive(tmp_path / f"a.{fmt}", fmt, "r", tag)
    s = _settings(tmp_path, arc, fmt, "r", tag)
    bindir = ffmpeg_tool.install(s, from_archive=arc, log=lambda *_: None)
    assert ffmpeg_tool.identity(s)["pinned"]
    monkeypatch.setattr(config, "pinned_ffmpeg_bin", lambda *a, **k: bindir)
    monkeypatch.setenv("PATH", "elsewhere")
    config.ensure_tool_path()
    assert os.environ["PATH"].split(os.pathsep)[0] == str(bindir)
    exe = next(bindir.glob("ffmpeg*"))
    exe.write_bytes(b"patched")
    ident = ffmpeg_tool.identity(s)
    assert not ident["pinned"] and "changed since provisioning" in ident["problem"]


def test_lock_pins_both_platforms_with_upstream_digests():
    pins = Settings().lock["ffmpeg"]["platforms"]
    assert set(pins) == {"windows-x64", "linux-x64"}
    for p in pins.values():
        assert p["url"].startswith("https://github.com/") and len(p["archive_sha256"]) == 64 and p["bytes"] > 10_000_000
