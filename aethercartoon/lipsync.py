"""Lip-sync backend selection and the optional Rhubarb Lip Sync tool (Campaign A5).

The pinned character compiler (character-skill-build `tools/scene.py --cues METHOD`, which runs `tools/cues.py`)
already supports four cue methods; this module decides which one a production uses and records it:

  auto       Rhubarb if the PINNED Rhubarb build is installed, otherwise spectral. The fallback and its reason are
             recorded in the manifest; a spectral fallback is never labelled phoneme-based.
  rhubarb    Rhubarb Lip Sync (phoneme recognition, PocketSphinx US-English model). Strict mode fails clearly when
             it is missing or is not the pinned build; --dev allows another build (output not release-qualified).
  spectral   no dependency: mouth shapes from where the voice's energy is (upstream default without Rhubarb).
  amplitude  no dependency: open/wider/widest with loudness.

The compiler is always called with the RESOLVED method (never upstream's own `auto`, which would switch silently when a
`rhubarb` appears on PATH), and with RHUBARB set to the verified executable only when Rhubarb was selected. The cache
key of a compiled scene contains the selected backend, plus the Rhubarb runtime digest only when it was used.

Rhubarb identity = `--version` and a SHA-256 over the executable and its `res/` tree (the recognizer models it loads),
compared with `aether.lock.json` for this platform. Upstream publishes no checksums; the pins are trust-on-first-use
digests of the official release archives (see docs/LIPSYNC.md). Production never downloads anything: `aether
install-rhubarb` is an explicit provisioning step that verifies the archive digest before extracting.
"""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath

from .config import AetherError, Settings
from .screenplay import LIPSYNC_BACKENDS as BACKENDS
from .util import sha256_file, stable_hash

DEFAULT = "auto"
PHONEME = frozenset({"rhubarb"})
INSTALL_HINT = "run `aether install-rhubarb` once while online (checksum-verified; see docs/LIPSYNC.md), or set RHUBARB"


def platform_tag() -> str | None:
    """Platforms with a pinned Rhubarb build. Others: Rhubarb unsupported (spectral/amplitude still work)."""
    if platform.machine().lower() not in ("amd64", "x86_64"):
        return None
    return {"win32": "windows-x64", "linux": "linux-x64"}.get(sys.platform)


def exe_name() -> str:
    return "rhubarb.exe" if sys.platform == "win32" else "rhubarb"


def spec(settings: Settings) -> dict:
    return settings.lock["rhubarb"]


def install_root(settings: Settings) -> Path:
    return Path(os.environ.get("AETHER_RHUBARB_DIR") or settings.root / "tools" / "rhubarb")


def installed_dir(settings: Settings, tag: str | None = None) -> Path:
    return install_root(settings) / f"{spec(settings)['version']}-{tag or platform_tag() or 'unsupported'}"


def locate(settings: Settings) -> tuple[Path | None, str | None]:
    """RHUBARB (upstream's own variable) > `aether install-rhubarb` location > PATH."""
    if os.environ.get("RHUBARB"):
        return Path(os.environ["RHUBARB"]), "RHUBARB"
    exe = installed_dir(settings) / exe_name()
    if exe.is_file():
        return exe, "installed"
    found = shutil.which("rhubarb")
    return (Path(found), "PATH") if found else (None, None)


def runtime_files(exe: Path) -> list[Path]:
    res = exe.parent / "res"
    return [exe, *sorted((f for f in res.rglob("*") if f.is_file()), key=lambda f: f.relative_to(exe.parent).as_posix())] if res.is_dir() else [exe]


def runtime_digest(exe: Path) -> str:
    """SHA-256 over (relative path, file SHA-256) of the executable and every file under res/ (portable: / paths)."""
    exe = Path(exe)
    files = runtime_files(exe)
    stamp = tuple((str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in files)
    return _digest(stamp, str(exe))


@lru_cache(maxsize=8)
def _digest(stamp: tuple, exe: str) -> str:
    root = Path(exe).parent
    entries = [[("rhubarb" if Path(p) == Path(exe) else Path(p).relative_to(root).as_posix()), sha256_file(p)] for p, _, _ in stamp]
    return stable_hash(entries)


def _version(exe: Path) -> str | None:
    try:
        p = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"version\s+(\S+)", (p.stdout or "") + (p.stderr or ""))
    return m.group(1) if p.returncode == 0 and m else None


def identify(settings: Settings) -> dict | None:
    """What Rhubarb this machine would use, and whether it is the pinned build. None: not found at all."""
    exe, origin = locate(settings)
    if exe is None:
        return None
    ident = {"origin": origin, "exe_name": exe.name, "version": None, "runtime_sha256": None, "platform": platform_tag(),
             "pinned": False, "problem": None}
    if not exe.is_file():
        ident["problem"] = f"{origin} points to a missing file ({exe.name})"
        return ident
    ident["version"] = _version(exe)
    ident["runtime_sha256"] = runtime_digest(exe)
    pin = spec(settings)["platforms"].get(platform_tag() or "")
    if ident["version"] is None:
        ident["problem"] = f"{exe.name} ({origin}) does not run or does not report a version"
    elif pin is None:
        ident["problem"] = f"no pinned Rhubarb build for this platform ({sys.platform}/{platform.machine()})"
    elif ident["version"] != spec(settings)["version"]:
        ident["problem"] = f"Rhubarb {ident['version']} ({origin}) is not the pinned {spec(settings)['version']}"
    elif ident["runtime_sha256"] != pin["runtime_sha256"]:
        ident["problem"] = f"Rhubarb runtime ({origin}) differs from the pinned {platform_tag()} build (digest {ident['runtime_sha256'][:12]})"
    else:
        ident["pinned"] = True
    ident["_exe"] = exe            # not recorded (machine path)
    return ident


@dataclass(frozen=True)
class Selection:
    requested: str
    selected: str
    fallback: str | None = None                  # why auto did not use Rhubarb
    rhubarb: dict | None = None                  # identity of the Rhubarb that was found (used or not)
    dev_problem: str | None = None               # --dev: an unpinned Rhubarb was used
    exe: Path | None = field(default=None, compare=False)

    @property
    def phoneme(self) -> bool:
        return self.selected in PHONEME

    def key(self) -> dict:
        """Compile-stage cache inputs: what changes the cue files."""
        return {"backend": self.selected, "rhubarb": self.rhubarb["runtime_sha256"] if self.selected == "rhubarb" else None}

    def record(self) -> dict:
        rh = {k: v for k, v in self.rhubarb.items() if not k.startswith("_")} if self.rhubarb else None
        return {"requested": self.requested, "selected": self.selected, "phoneme_based": self.phoneme, "fallback": self.fallback,
                "rhubarb": rh, "dev_problem": self.dev_problem}

    def env(self, base: dict) -> dict:
        env = dict(base)
        env.pop("RHUBARB", None)
        if self.selected == "rhubarb":
            env["RHUBARB"] = str(self.exe)
        return env


def select(requested: str, ident: dict | None, mode: str = "strict") -> Selection:
    if requested not in BACKENDS:
        raise AetherError(f"lipsync: unknown backend {requested!r}; use one of {BACKENDS}")
    if requested in ("spectral", "amplitude"):
        return Selection(requested, requested, rhubarb=ident)
    exe = ident.get("_exe") if ident else None
    if requested == "auto":
        if ident and ident["pinned"]:
            return Selection("auto", "rhubarb", rhubarb=ident, exe=exe)
        reason = ident["problem"] if ident else "Rhubarb is not installed"
        return Selection("auto", "spectral", fallback=reason, rhubarb=ident)
    if ident is None:
        raise AetherError(f"lipsync=rhubarb: Rhubarb Lip Sync is not installed (no RHUBARB, no `aether install-rhubarb` copy, "
                          f"not on PATH). Nothing was produced. To install: {INSTALL_HINT}. Or choose --lipsync spectral.")
    if ident["pinned"]:
        return Selection("rhubarb", "rhubarb", rhubarb=ident, exe=exe)
    if mode == "strict" or ident["version"] is None or not (exe and exe.is_file()):
        raise AetherError(f"lipsync=rhubarb (strict): {ident['problem']}. Nothing was produced. {INSTALL_HINT}"
                          + ("; or use --dev to build with it anyway (output marked not release-qualified)." if mode == "strict" else "."))
    return Selection("rhubarb", "rhubarb", rhubarb=ident, dev_problem=ident["problem"], exe=exe)


# --------------------------------------------------------------------------------------------- provisioning
def _safe_member(name: str, root: str) -> str | None:
    """Relative path inside `root/` of a zip member we keep (executable, res/**, license), or None. Rejects traversal."""
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or not p.parts or p.parts[0] != root:
        return None
    rel = PurePosixPath(*p.parts[1:])
    if not rel.parts or name.endswith("/"):
        return None
    if rel.as_posix() in ("rhubarb", "rhubarb.exe", "LICENSE.md", "README.adoc") or rel.parts[0] == "res":
        return rel.as_posix()
    return None


def _download(url: str, dest: Path) -> None:
    import urllib.request

    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:      # noqa: S310 (pinned https URL)
        shutil.copyfileobj(r, f, 1 << 20)


def install(settings: Settings, from_zip: Path | None = None, tag: str | None = None, log=print) -> Path:
    """Provision the pinned Rhubarb build into tools/rhubarb/<version>-<platform>/ (or $AETHER_RHUBARB_DIR).

    The archive digest is checked BEFORE anything is extracted, and the extracted runtime digest after; the folder
    appears atomically. With `from_zip`, a manually downloaded archive is verified the same way (no network)."""
    tag = tag or platform_tag()
    pin = spec(settings)["platforms"].get(tag or "")
    if pin is None:
        raise AetherError(f"no pinned Rhubarb build for {sys.platform}/{platform.machine()}; Rhubarb is unsupported here "
                          f"(supported: {sorted(spec(settings)['platforms'])}). Use --lipsync spectral.")
    dest = installed_dir(settings, tag)
    exe = dest / ("rhubarb.exe" if tag.startswith("windows") else "rhubarb")
    if exe.is_file() and runtime_digest(exe) == pin["runtime_sha256"]:
        log(f"Rhubarb {spec(settings)['version']} ({tag}) already installed and verified: {dest}")
        return exe
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = dest.parent / f".download-{os.getpid()}.zip"
    work = dest.parent / f".extract-{os.getpid()}"
    try:
        if from_zip is None:
            if settings.offline:
                raise AetherError("install-rhubarb needs the network (or --from-zip FILE); refusing in offline mode")
            log(f"downloading {pin['url']} ({pin['bytes'] / 1e6:.1f} MB)")
            _download(pin["url"], tmp_zip)
            archive = tmp_zip
        else:
            archive = Path(from_zip)
        h = hashlib.sha256()
        with open(archive, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        size = archive.stat().st_size
        if h.hexdigest() != pin["zip_sha256"] or size != pin["bytes"]:
            raise AetherError(f"Rhubarb archive digest mismatch: sha256 {h.hexdigest()[:16]}… / {size} bytes, pinned "
                              f"{pin['zip_sha256'][:16]}… / {pin['bytes']} bytes. Nothing was installed.")
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        kept = 0
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                rel = _safe_member(info.filename, pin["archive_root"])
                if rel is None:
                    continue
                out = work / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                kept += 1
        wexe = work / exe.name
        if not wexe.is_file():
            raise AetherError(f"Rhubarb archive has no {pin['archive_root']}/{exe.name}")
        if os.name == "posix":
            wexe.chmod(0o755)
        got = runtime_digest(wexe)
        if got != pin["runtime_sha256"]:
            raise AetherError(f"extracted Rhubarb runtime digest {got[:12]} != pinned {pin['runtime_sha256'][:12]}. Nothing was installed.")
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(work, dest)
        log(f"Rhubarb {spec(settings)['version']} ({tag}) installed and verified ({kept} files): {dest}")
        return exe
    finally:
        tmp_zip.unlink(missing_ok=True)
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
