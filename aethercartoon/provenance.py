"""Effective dependency identity (A2 / AC-04, AC-11).

Cache keys and manifests use what will actually execute, not just a git HEAD:
  * character-skill-build: content SHA-256 over every file that affects a build (compiler, cue tools, browser
    runner, built rig bundle, vendored GSAP, configs), plus HEAD and the list of dirty/untracked relevant files.
  * tools: FFmpeg version + configuration line, browser executable digest, Node version, and the provisioned
    HyperFrames runtime (A6: package-lock SHA-256, installed CLI tree digest, pinned chrome-headless-shell tree digest).
    The mouth-cue backend and the Rhubarb identity are resolved by lipsync.py (A5) and keyed by the pipeline.
  * TTS: kokoro-onnx / onnxruntime / phonemizer / espeakng-loader versions, model + voices SHA-256.

Policy: "strict" (default) requires character-skill-build at the commit pinned in aether.lock.json with no
dirty relevant files and a HyperFrames runtime that verifies against packaging/hyperframes (renderer.identity). "dev" (--dev) accepts anything, records the actual fingerprints and marks the output
release_qualified: false. Keys are content-based in both modes, so dev builds never collide with strict ones.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from . import renderer
from .config import AetherError, Settings
from .util import sha256_file, stable_hash

# Paths (relative to the character-skill-build root) whose bytes affect a compiled composition.
CSB_RELEVANT = ("tools/scene.py", "tools/scenelib", "tools/cues.py", "tools/chrome_run.py", "tools/chrome.sh",
                "tools/serve.py", "tools/action-catalog.json", "dist/character.slim.js", "vendor", "configs", "foundry")


def _git(root: Path, *args) -> str:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise AetherError(f"git {' '.join(args)} failed in {root}: {p.stderr.strip()[-200:]}")
    return p.stdout


def _relevant_files(root: Path) -> list[Path]:
    files = []
    for rel in CSB_RELEVANT:
        p = root / rel
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files += [f for f in p.rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    return sorted(files, key=lambda f: f.relative_to(root).as_posix())


def csb_fingerprint(root: Path) -> dict:
    root = Path(root)
    head = _git(root, "rev-parse", "HEAD").strip()
    status = _git(root, "status", "--porcelain", "--untracked-files=all", "--", *CSB_RELEVANT)
    dirty = sorted(line[3:].strip() for line in status.splitlines() if line.strip())
    h = hashlib.sha256()
    files = _relevant_files(root)
    for f in files:
        h.update(f.relative_to(root).as_posix().encode("utf-8") + b"\0" + sha256_file(f).encode("ascii") + b"\n")
    return {"commit": head, "dirty": dirty, "content_sha256": h.hexdigest(), "files": len(files)}


def _tool_line(exe: str) -> tuple[str, str]:
    p = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = p.stdout.splitlines()
    version = lines[0] if lines else "unknown"
    config = next((ln for ln in lines if ln.startswith("configuration:")), "")
    return version, hashlib.sha256(config.encode()).hexdigest()[:16]


def ffmpeg_identity() -> dict:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise AetherError("ffmpeg not found")
    v, cfg = _tool_line(exe)
    return {"version": v.replace("ffmpeg version ", "").split(" Copyright")[0], "configuration_sha": cfg, "sha256": _file_digest(exe)}


def _file_digest(path: str) -> str:
    # A process can produce several films (batch/API). A file path is not a content identity;
    # hash again for each run, even if its size and timestamp are unchanged.
    return sha256_file(path)


def browser_identity(settings: Settings) -> dict:
    chrome = settings.chrome()
    if not chrome:
        raise AetherError("no Chrome/Chromium found (set CHROME)")
    return {"name": Path(chrome).name, "sha256": _file_digest(chrome)}


def node_version() -> str:
    exe = shutil.which("node")
    if not exe:
        return "missing"
    return subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip()


def _dist(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "missing"


def tts_identity(settings: Settings) -> dict:
    return {
        "kokoro-onnx": _dist("kokoro-onnx"), "onnxruntime": _dist("onnxruntime"), "phonemizer": _dist("phonemizer"),
        "espeakng-loader": _dist("espeakng-loader"), "provider": "CPUExecutionProvider",
        "model_sha256": _file_digest(str(settings.model_path)), "voices_sha256": _file_digest(str(settings.voices_path)),
    }


class Provenance:
    """Collected once per run; `check()` enforces the policy before any expensive work."""

    def __init__(self, settings: Settings, mode: str = "strict"):
        if mode not in ("strict", "dev"):
            raise AetherError(f"unknown provenance mode {mode!r}")
        self.s, self.mode = settings, mode
        self.csb = csb_fingerprint(settings.require_char_root())
        self.ffmpeg = ffmpeg_identity()
        from . import ffmpeg_tool

        pin = ffmpeg_tool.identity(settings, full=False)
        self.ffmpeg_pin = {"pinned": pin["pinned"] and pin["binaries"]["ffmpeg"] == self.ffmpeg["sha256"], "version": pin["version"],
                           "problem": pin["problem"]}
        self.browser = browser_identity(settings)
        self.node = node_version()
        self.hyperframes = settings.hyperframes_version
        self.renderer = renderer.identity(settings, full=True)

    def check(self) -> None:
        problems = []
        if self.csb["commit"] != self.s.char_commit_pinned:
            problems.append(f"character-skill-build is at {self.csb['commit'][:12]}, aether.lock.json pins {self.s.char_commit_pinned[:12]}")
        if self.csb["dirty"]:
            problems.append(f"character-skill-build has uncommitted relevant changes: {self.csb['dirty'][:5]}")
        if self.hyperframes != self.s.lock["hyperframes_cli"]:
            problems.append(f"HYPERFRAMES_VERSION={self.hyperframes} differs from the pinned {self.s.lock['hyperframes_cli']}")
        rend = getattr(self, "renderer", None) or {"ok": False, "problem": "HyperFrames runtime not checked"}
        if not rend["ok"]:
            problems.append(f"renderer: {rend['problem']}")
        self.problems = problems
        if problems and self.mode == "strict":
            raise AetherError("dependency policy (strict): " + "; ".join(problems) +
                              ". Your files were not changed. Use --dev to build anyway (output marked not release-qualified).")

    @property
    def release_qualified(self) -> bool:
        return self.mode == "strict" and not getattr(self, "problems", [])

    # Inputs that change each stage's output:
    def compile_inputs(self) -> dict:
        return {"csb": self.csb["content_sha256"], "browser": self.browser["sha256"], "node": self.node}

    def render_inputs(self) -> dict:
        return {"hyperframes": self.hyperframes, "node": self.node, "runtime": renderer.key_inputs(self.renderer)}

    def ffmpeg_inputs(self) -> dict:
        return dict(self.ffmpeg)

    def record(self) -> dict:
        return {"mode": self.mode, "release_qualified": self.release_qualified, "problems": getattr(self, "problems", []),
                "character_skill_build": self.csb, "ffmpeg": {**self.ffmpeg, "pin": getattr(self, "ffmpeg_pin", None)}, "browser": self.browser,
                "node": self.node, "hyperframes_cli": self.hyperframes, "renderer": self.renderer, "python": sys.version.split()[0],
                "key": stable_hash([self.compile_inputs(), self.render_inputs(), self.ffmpeg_inputs()])}
