"""Paths, pinned versions and the subprocess environment for the external tools."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK_FILE = ROOT / "aether.lock.json"


class AetherError(RuntimeError):
    """A user-facing failure: printed without a traceback by the CLI."""


def load_lock() -> dict:
    with open(LOCK_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def _first_existing(paths):
    for p in paths:
        if p and Path(p).is_file():
            return str(Path(p))
    return None


def _find_winget_ffmpeg() -> str | None:
    """A winget install changes PATH only for new shells; find FFmpeg's bin folder directly."""
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    links = local / "Microsoft" / "WinGet" / "Links"
    if (links / "ffmpeg.exe").exists():
        return str(links)
    for exe in sorted((local / "Microsoft" / "WinGet" / "Packages").glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe"), reverse=True):
        return str(exe.parent)
    return None


def platform_tag() -> str | None:
    """Platforms with pinned native tool builds (FFmpeg, Rhubarb)."""
    import platform

    if platform.machine().lower() not in ("amd64", "x86_64"):
        return None
    return {"win32": "windows-x64", "linux": "linux-x64"}.get(sys.platform)


def pinned_ffmpeg_bin(root: Path = ROOT, lock: dict | None = None) -> Path | None:
    """tools/ffmpeg/<version>-<platform>/bin when `aether install-ffmpeg` provisioned it (ffmpeg_tool verifies it)."""
    try:
        lock = lock or load_lock()
        ver = lock["ffmpeg"]["version"]
    except (OSError, KeyError, ValueError):
        return None
    tag = platform_tag()
    d = root / "tools" / "ffmpeg" / f"{ver}-{tag}" / "bin"
    exe = d / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    return d if tag and exe.is_file() else None


def ensure_tool_path() -> None:
    """Make ffmpeg/ffprobe reachable in this process (and children): the pinned project-local build first (A6),
    else a winget install from a shell opened before the install. AETHER_SYSTEM_FFMPEG=1 skips the pinned build."""
    pinned = None if os.environ.get("AETHER_SYSTEM_FFMPEG") == "1" else pinned_ffmpeg_bin()
    if pinned is not None:
        parts = os.environ.get("PATH", "").split(os.pathsep)
        if not parts or os.path.normcase(parts[0]) != os.path.normcase(str(pinned)):
            os.environ["PATH"] = os.pathsep.join([str(pinned), *parts])
        return
    if sys.platform == "win32" and not shutil.which("ffmpeg"):
        found = _find_winget_ffmpeg()
        if found:
            os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + found


ensure_tool_path()


@dataclass
class Settings:
    """Everything the pipeline needs to locate. Override with environment variables or arguments."""

    root: Path = ROOT
    char_root: Path = field(default_factory=lambda: Path(os.environ.get("AETHER_CHAR_ROOT", Path.home() / "character-skill-build")))
    models_dir: Path = field(default_factory=lambda: Path(os.environ.get("AETHER_MODELS", ROOT / "models" / "kokoro")))
    cache_dir: Path = field(default_factory=lambda: Path(os.environ.get("AETHER_CACHE", ROOT / "cache")))
    output_dir: Path = field(default_factory=lambda: Path(os.environ.get("AETHER_OUTPUT", ROOT / "outputs")))
    library_dir: Path = field(default_factory=lambda: Path(os.environ.get("AETHER_LIBRARY", ROOT / "library")))
    build_dir: Path = field(default_factory=lambda: Path(os.environ.get("AETHER_BUILD", ROOT / "build")))
    # Extra trusted folders screenplay assets may come from (besides the screenplay's own folder).
    asset_roots: list = field(default_factory=lambda: [Path(p) for p in os.environ.get("AETHER_ASSET_ROOTS", "").split(os.pathsep) if p])
    offline: bool = False
    lock: dict = field(default_factory=load_lock)

    def __post_init__(self):
        # A9 / NEW-A9-02: relative roots (e.g. AETHER_BUILD=reports\workuild) are resolved against the working
        # directory NOW. Child processes run in other directories (the upstream compiler), so a relative path handed
        # to them pointed nowhere ("scene: no such file"). absolute(), not resolve(): links are kept as configured.
        for name in ("root", "char_root", "models_dir", "cache_dir", "output_dir", "library_dir", "build_dir"):
            object.__setattr__(self, name, Path(getattr(self, name)).absolute())
        object.__setattr__(self, "asset_roots", [Path(r).absolute() for r in self.asset_roots])

    @property
    def hyperframes_version(self) -> str:
        return os.environ.get("HYPERFRAMES_VERSION", self.lock["hyperframes_cli"])

    @property
    def model_path(self) -> Path:
        return self.models_dir / self.lock["kokoro"]["model"]["file"]

    @property
    def voices_path(self) -> Path:
        return self.models_dir / self.lock["kokoro"]["voices"]["file"]

    @property
    def char_commit_pinned(self) -> str:
        return self.lock["dependencies"]["character-skill-build"]["commit"]

    def char_commit(self) -> str | None:
        try:
            out = subprocess.run(["git", "-C", str(self.char_root), "rev-parse", "HEAD"], capture_output=True, text=True)
            return out.stdout.strip() or None
        except OSError:
            return None

    def chrome(self) -> str | None:
        if os.environ.get("CHROME"):
            return os.environ["CHROME"]
        if sys.platform == "win32":
            cands = [
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
                Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
            ]
        else:
            cands = [shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")]
            cands.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        found = _first_existing(cands)
        return found.replace("\\", "/") if found else None

    def env(self) -> dict:
        """Environment for scene.py / HyperFrames / FFmpeg child processes."""
        env = dict(os.environ)
        env.update(
            PYTHONUTF8="1",
            PYTHONIOENCODING="utf-8",
            HYPERFRAMES_NO_TELEMETRY="1",
            DO_NOT_TRACK="1",
            ONNX_PROVIDER="CPUExecutionProvider",
            HYPERFRAMES_VERSION=self.hyperframes_version,
        )
        chrome = self.chrome()
        if chrome:
            env["CHROME"] = chrome
        path = env.get("PATH", "")
        extra = []
        if sys.platform == "win32":
            # Windows compatibility for the unmodified character-skill-build fork (see compat/win/README.md):
            #  * sitecustomize.py: select() on pipes + PATHEXT resolution of bare npx / sh commands in subprocess (upstream tools)
            #  * bin/python3: upstream sh scripts call python3
            #  * Git for Windows provides sh.exe for tools/chrome.sh
            shim = str(self.root / "compat" / "win")
            env["PYTHONPATH"] = shim + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            extra.append(str(self.root / "compat" / "win" / "bin"))
            git_bin = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin"
            if git_bin.is_dir():
                extra.append(str(git_bin))
        env["PATH"] = os.pathsep.join([path, *extra])
        if self.offline:
            env.update(
                AETHER_OFFLINE="1",                 # compat/win shim: browsers get a dead proxy + no background networking
                npm_config_offline="true",          # any npm a child runs may only use the local npm cache
                npm_config_prefer_offline="true",
                HF_HUB_OFFLINE="1",
                # Any HTTP client that honours proxy variables fails fast instead of reaching the network.
                HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9",
                http_proxy="http://127.0.0.1:9", https_proxy="http://127.0.0.1:9",
                NO_PROXY="127.0.0.1,localhost,::1", no_proxy="127.0.0.1,localhost,::1",
            )
        return env

    def require_char_root(self) -> Path:
        if not (self.char_root / "tools" / "scene.py").is_file():
            raise AetherError(f"character-skill-build not found at {self.char_root} (run install.ps1 or set AETHER_CHAR_ROOT)")
        return self.char_root
