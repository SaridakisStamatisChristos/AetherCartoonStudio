"""Pinned, project-local HyperFrames runtime (A6 / AC-11): online provisioning separated from offline production.

v0.1 rendered with `npx --yes hyperframes@<ver>`: npx resolved the CLI's 127-package dependency graph from caret ranges
at first use on each machine (no committed lock, no integrity check of what ran), `doctor` itself could trigger that
install, and the CLI then found or DOWNLOADED its own chrome-headless-shell and kept render history in ~/.cache.

Now:
  * `aether install-renderer` (run by install.ps1 / provision-linux.sh, online once) runs
    `npm ci --ignore-scripts` from the committed packaging/hyperframes/package-lock.json (every package pinned with
    an integrity hash) into tools/hyperframes/<ver>/, then provisions the CLI's managed chrome-headless-shell into the
    same folder (`hyperframes browser ensure`, or a copy of an existing download with --offline), and writes a stamp
    with the lock SHA-256 and the content digests of the installed CLI tree and of the browser tree. Nothing is
    replaced unless it fails verification (or --force).
  * production calls `node <dir>/node_modules/hyperframes/bin/hyperframes.mjs` with HYPERFRAMES_BROWSER_PATH set to
    the provisioned browser (so the CLI's find-or-download logic never runs) and a per-render HYPERFRAMES_CACHE_DIR
    that is discarded afterwards. No npx, no background installs.
  * identity() verifies the stamp and (full=True) re-hashes both trees; the digests are part of every render key.

Upstream @puppeteer/browsers publishes no checksums for chrome-headless-shell: its digest is trust-on-first-use,
recorded in the stamp at provisioning time (like Rhubarb in A5).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .config import AetherError, Settings
from .util import sha256_file, stable_hash

STAMP = ".aether-renderer.json"
STAMP_VERSION = 1
ENTRY = Path("node_modules") / "hyperframes" / "bin" / "hyperframes.mjs"
BROWSER_DIR = "hf-cache"          # HYPERFRAMES_CACHE_DIR used only while provisioning the browser


def packaging_dir(s: Settings) -> Path:
    return s.root / "packaging" / "hyperframes"


def lock_sha256(s: Settings) -> str:
    return sha256_file(packaging_dir(s) / "package-lock.json")


def install_dir(s: Settings) -> Path:
    override = os.environ.get("AETHER_HYPERFRAMES_DIR")
    return Path(override) if override else s.root / "tools" / "hyperframes" / s.hyperframes_version


# Files Chrome itself writes next to its executable at run time (Windows: debug.log, its default log location).
# Never loaded as code; observed on windows-2022 CI. Only these exact names are left out of the browser digest.
BROWSER_RUNTIME_FILES = frozenset({"debug.log"})


def tree_files(root: Path, ignore_names: frozenset = frozenset()) -> dict:
    """{relative POSIX path: SHA-256} of every regular file under root (except files named in ignore_names)."""
    return {p.relative_to(root).as_posix(): sha256_file(p) for p in sorted(root.rglob("*"))
            if p.is_file() and not p.is_symlink() and p.name not in ignore_names}


def tree_digest(root: Path, files: dict | None = None) -> dict:
    """Content digest of every regular file under root (relative POSIX path + SHA-256), order-independent."""
    files = tree_files(root) if files is None else files
    return {"files": len(files), "bytes": sum((root / f).stat().st_size for f in files), "sha256": stable_hash(files)}


def tree_diff(recorded: dict, now: dict, limit: int = 6) -> str:
    added = sorted(set(now) - set(recorded))
    removed = sorted(set(recorded) - set(now))
    changed = sorted(f for f in set(now) & set(recorded) if now[f] != recorded[f])
    parts = [f"{what}: {names[:limit]}{' ...' if len(names) > limit else ''}" for what, names in
             (("added", added), ("removed", removed), ("changed", changed)) if names]
    return "; ".join(parts) or "no per-file difference"


def _browser_exe_name() -> str:
    return "chrome-headless-shell.exe" if sys.platform == "win32" else "chrome-headless-shell"


def find_browser(cache_root: Path, version: str) -> Path | None:
    """The managed chrome-headless-shell <version> inside a HyperFrames cache dir (any platform folder)."""
    base = cache_root / "chrome" / "chrome-headless-shell"
    for d in sorted(base.glob(f"*-{version}")) if base.is_dir() else []:
        for exe in d.rglob(_browser_exe_name()):
            if exe.is_file():
                return exe
    return None


def managed_browser_version(entry_root: Path) -> str:
    """The chrome-headless-shell version the installed CLI pins (CHROME_VERSION in its dist bundle)."""
    import re

    for js in sorted((entry_root / "node_modules" / "hyperframes" / "dist").glob("*.js")):
        m = re.search(r'var CHROME_VERSION = "([0-9.]+)"', js.read_text(encoding="utf-8", errors="replace"))
        if m:
            return m.group(1)
    raise AetherError(f"cannot find the managed browser version in {entry_root} (unexpected HyperFrames build)")


def _run(cmd: list, *, cwd: Path, env: dict, what: str, timeout: int = 1800) -> None:
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if p.returncode != 0:
        raise AetherError(f"{what} failed (exit {p.returncode}): {(p.stderr or p.stdout).strip()[-1500:]}")


def _npm() -> str:
    exe = shutil.which("npm.cmd" if sys.platform == "win32" else "npm")
    if not exe:
        raise AetherError("npm not found: install Node.js 22+ (see README.md)")
    return exe


def _node() -> str:
    exe = shutil.which("node")
    if not exe:
        raise AetherError("node not found: install Node.js 22+ (see README.md)")
    return exe


def read_stamp(d: Path) -> dict | None:
    try:
        rec = json.loads((d / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and rec.get("stamp_version") == STAMP_VERSION else None


def identity(s: Settings, *, full: bool = True) -> dict:
    """What will execute, and whether it matches the lock. Never installs anything.

    Returns {ok, problem, dir, version, lock_sha256, cli_tree, browser: {version, path, tree}, ...}. full=True
    re-hashes the CLI and browser trees instead of trusting the stamp.
    """
    d = install_dir(s)
    out = {"ok": False, "problem": None, "dir": str(d), "version": s.hyperframes_version}
    rec = read_stamp(d)
    if rec is None:
        out["problem"] = f"HyperFrames runtime not installed at {d}: run `aether install-renderer` (online once; see docs/PROVISIONING.md)"
        return out
    out.update(version=rec["version"], lock_sha256=rec["lock_sha256"], cli_tree=rec["cli_tree"], browser=rec["browser"], node=rec.get("node"))
    entry = d / ENTRY
    exe = d / rec["browser"]["path"]
    problems = []
    if rec["version"] != s.hyperframes_version:
        problems.append(f"installed CLI {rec['version']} != requested {s.hyperframes_version}")
    if rec["lock_sha256"] != lock_sha256(s):
        problems.append("installed from a different package-lock.json than packaging/hyperframes (run aether install-renderer)")
    if not entry.is_file():
        problems.append(f"CLI entry missing: {entry}")
    if not exe.is_file():
        problems.append(f"provisioned browser missing: {exe}")
    if full and not problems:
        cli_files = tree_files(d / "node_modules")
        cli = tree_digest(d / "node_modules", cli_files)
        if cli["sha256"] != rec["cli_tree"]["sha256"]:
            problems.append(f"installed CLI tree changed since provisioning (digest {cli['sha256'][:12]} != {rec['cli_tree']['sha256'][:12]}; "
                            f"{tree_diff(rec.get('cli_files', {}), cli_files)})")
        broot = d / rec["browser"]["root"]
        br_files = tree_files(broot, BROWSER_RUNTIME_FILES)
        br = tree_digest(broot, br_files)
        if br["sha256"] != rec["browser"]["tree"]["sha256"]:
            problems.append(f"provisioned browser changed since provisioning (digest {br['sha256'][:12]} != {rec['browser']['tree']['sha256'][:12]}; "
                            f"{tree_diff(rec['browser'].get('files', {}), br_files)})")
    out["ok"] = not problems
    out["problem"] = "; ".join(problems) or None
    return out


def key_inputs(ident: dict) -> dict:
    """The part of the identity that changes rendered pixels/audio."""
    return {"version": ident.get("version"), "lock": ident.get("lock_sha256"), "cli": (ident.get("cli_tree") or {}).get("sha256"),
            "browser": (ident.get("browser") or {}).get("version"), "browser_tree": ((ident.get("browser") or {}).get("tree") or {}).get("sha256")}


def command(s: Settings) -> list[str]:
    d = install_dir(s)
    entry = d / ENTRY
    if not entry.is_file():
        raise AetherError(f"HyperFrames runtime not installed at {d}: run `aether install-renderer` (see docs/PROVISIONING.md)")
    return [_node(), str(entry)]


# A7: browser capture mode. HyperFrames' default ("auto") probes for a GPU and uses it when found. On a Windows laptop
# with an AMD iGPU, two GPU renders of byte-identical compositions differed in 18-22% of frames (max |d| 61 of 255),
# enough to move borderline A5 mouth measurements; software (SwiftShader) capture gave bit-identical renders run to
# run (reports: A7 evidence, determinism). The qualified default is therefore software; PRODUCER_BROWSER_GPU_MODE=
# hardware|auto opts into the GPU (faster on CPU time, not reproducible). The mode is part of the render cache key.
GPU_MODES = ("software", "hardware", "auto")
DEFAULT_GPU_MODE = "software"


def gpu_mode(base: dict) -> str:
    mode = (base.get("PRODUCER_BROWSER_GPU_MODE") or DEFAULT_GPU_MODE).strip().lower()
    if mode not in GPU_MODES:
        raise AetherError(f"PRODUCER_BROWSER_GPU_MODE={mode!r}: must be one of {GPU_MODES}")
    return mode


def render_env(s: Settings, base: dict, cache_dir: Path) -> dict:
    """Environment for one render: the provisioned browser, a private disposable CLI cache, the capture GPU mode."""
    d = install_dir(s)
    rec = read_stamp(d)
    if rec is None:
        raise AetherError(f"HyperFrames runtime not installed at {d}: run `aether install-renderer`")
    env = dict(base)
    env.update(HYPERFRAMES_BROWSER_PATH=str(d / rec["browser"]["path"]), HYPERFRAMES_CACHE_DIR=str(cache_dir),
               HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1", HYPERFRAMES_SKIP_SKILLS="1",
               CHROME_LOG_FILE=str(Path(cache_dir) / "chrome_debug.log"),   # keep Chrome's log out of the provisioned tree
               PRODUCER_BROWSER_GPU_MODE=gpu_mode(base),
               # A7 speed: HyperFrames' static-frame dedup predicts and verifies held frames before capture. Character
               # scenes always move (idle breathing/blinks): it reused 14-16 frames per scene (~2 s of capture) but
               # delayed the first worker by ~6 s and the second by ~13 s. Off, the frames are identical (framemd5 of
               # a 1338-frame scene) and the render 9 s faster. An explicit HF_STATIC_DEDUP is respected.
               HF_STATIC_DEDUP=base.get("HF_STATIC_DEDUP") or "false")
    env.pop("PRODUCER_HEADLESS_SHELL_PATH", None)
    return env


# A7: capture workers. HyperFrames sizes its pool from cores and TOTAL memory (16 GB laptop, a-day-out 1080p: 5 workers,
# process tree 7.9 GB, available RAM down to 33 MB, paging), and before every scene launches an extra browser for ~10 s
# to "measure capture speed" -- unless the worker count is given explicitly. The engine therefore passes --workers N:
# HyperFrames' own auto rule (0.9.52 computeWorkerSizing: min(cores-2, frames/30, 6), floor 2 from 120 frames, 1 below
# 60 frames), additionally capped by the memory AVAILABLE at render start, keeping RESERVE_MB free. AETHER_RENDER_WORKERS=N
# forces N; =auto leaves sizing (and calibration) to HyperFrames.
# Memory model (A7, software capture, 1080p, measured process trees on the 15 GB laptop): a render costs a fixed BASE_MB
# (Node + HyperFrames' x264 encoder, ~0.85 GB alone since it runs one thread per logical CPU) plus WORKER_MB per capture
# browser: 2 workers 2.1-2.6 GB, 3 workers 3.1-3.5 GB (dense 14-clip scene: 3.47 GB, free RAM down to 1006 MB from
# ~4.5 GB at 700 MB/worker), 5 and 7 workers >= 4.5 / 5.5 GB while still starting (stopped by the sweep's 1 GB guard).
# WORKER_MB = 800 covers every measurement. The A7 first cut charged 1400 MB per worker with no base, which left
# 1 worker at 2.9-3.7 GB free.
# Both terms scale with canvas area. Worker count never changes the frames rendered (software capture: identical films
# with 2 and 3 workers, A7 evidence).
BASE_MB = 1200
WORKER_MB = 800
RESERVE_MB = 1024
MAX_WORKERS = 16
HF_MIN_FRAMES_PER_WORKER, HF_SAFE_MAX, HF_MIN_PARALLEL_FRAMES = 30, 6, 120


def memory_cap(canvas, available_mb: float | None) -> int | None:
    if available_mb is None:
        return None
    area = canvas[0] * canvas[1] / (1920 * 1080)
    base, per = max(400.0, BASE_MB * area), max(250.0, WORKER_MB * area)
    return max(1, min(MAX_WORKERS, int((available_mb - RESERVE_MB - base) // per)))


def render_workers(frames: int, canvas, available_mb: float | None, override: str | None = None, cpus: int | None = None) -> int | None:
    """--workers for one render, or None to let HyperFrames size the pool itself (and calibrate)."""
    if override:
        if override.strip().lower() == "auto":
            return None
        n = int(override)
        if n < 1:
            raise AetherError(f"AETHER_RENDER_WORKERS={override!r}: must be a positive integer or 'auto'")
        return min(n, MAX_WORKERS)
    cpus = cpus or os.cpu_count() or 1
    if frames < 2 * HF_MIN_FRAMES_PER_WORKER:
        n = 1
    else:
        n = max(2 if frames >= HF_MIN_PARALLEL_FRAMES else 1, min(max(1, cpus - 2), frames // HF_MIN_FRAMES_PER_WORKER, HF_SAFE_MAX))
    cap = memory_cap(canvas, available_mb)
    return n if cap is None else max(1, min(n, cap))


def _default_hf_cache() -> Path:
    named = os.environ.get("HYPERFRAMES_CACHE_DIR")
    return Path(named) if named else Path.home() / ".cache" / "hyperframes"


def install(s: Settings, *, offline: bool = False, force: bool = False, log=print) -> dict:
    """Provision the pinned runtime. Idempotent: a verified install is left untouched (unless force)."""
    d = install_dir(s)
    if s.hyperframes_version != s.lock["hyperframes_cli"]:
        raise AetherError(f"install-renderer provisions only the pinned HyperFrames {s.lock['hyperframes_cli']} "
                          f"(HYPERFRAMES_VERSION={s.hyperframes_version}); packaging/hyperframes holds that lock")
    if not force:
        cur = identity(s, full=True)
        if cur["ok"]:
            log(f"HyperFrames {cur['version']} runtime already provisioned and verified at {d}")
            return cur
    pkg = packaging_dir(s)
    if json.loads((pkg / "package.json").read_text(encoding="utf-8"))["dependencies"].get("hyperframes") != s.hyperframes_version:
        raise AetherError(f"{pkg / 'package.json'} does not pin hyperframes {s.hyperframes_version}")
    stage = d.with_name(f"{d.name}.partial-{os.getpid()}-{time.monotonic_ns()}")
    stage.mkdir(parents=True)
    try:
        for f in ("package.json", "package-lock.json"):
            shutil.copyfile(pkg / f, stage / f)
        env = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1", npm_config_fund="false", npm_config_audit="false",
                   npm_config_update_notifier="false")
        cmd = [_npm(), "ci", "--ignore-scripts", "--no-audit", "--no-fund"] + (["--offline"] if offline else [])
        log(f"npm ci (locked: {len(json.loads((pkg / 'package-lock.json').read_text(encoding='utf-8'))['packages']) - 1} packages, "
            f"integrity-checked){' from the npm cache only' if offline else ''} -> {stage.name}")
        _run(cmd, cwd=stage, env=env, what="npm ci for the HyperFrames runtime" + (" (offline: needs the packages in the npm cache)" if offline else ""))
        p = subprocess.run([_node(), str(stage / ENTRY), "--version"], capture_output=True, text=True, env=env, timeout=120)
        if p.returncode != 0 or p.stdout.strip() != s.hyperframes_version:
            raise AetherError(f"installed CLI reports {p.stdout.strip()!r} (exit {p.returncode}), expected {s.hyperframes_version}")
        bversion = managed_browser_version(stage)
        bcache = stage / BROWSER_DIR
        src = find_browser(_default_hf_cache(), bversion)
        if src is not None:
            # Reuse an existing download of exactly the managed version (no network); it is hashed below.
            plat_dir = src.parent
            while plat_dir.parent.name != "chrome-headless-shell":
                plat_dir = plat_dir.parent
            log(f"browser: copying existing chrome-headless-shell {bversion} from {plat_dir}")
            shutil.copytree(plat_dir, bcache / "chrome" / "chrome-headless-shell" / plat_dir.name)
        elif offline:
            raise AetherError(f"offline: chrome-headless-shell {bversion} is not in {_default_hf_cache()}; provision online once")
        else:
            log(f"browser: hyperframes browser ensure (chrome-headless-shell {bversion})")
            _run([_node(), str(stage / ENTRY), "browser", "ensure"], cwd=stage, env=dict(env, HYPERFRAMES_CACHE_DIR=str(bcache)),
                 what="hyperframes browser ensure")
        exe = find_browser(bcache, bversion)
        if exe is None:
            raise AetherError(f"chrome-headless-shell {bversion} not found after provisioning")
        p = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60)
        broot = exe.parent
        while broot.parent.name != "chrome-headless-shell":
            broot = broot.parent
        cli_files = tree_files(stage / "node_modules")
        br_files = tree_files(broot, BROWSER_RUNTIME_FILES)
        rec = {
            "stamp_version": STAMP_VERSION, "version": s.hyperframes_version, "lock_sha256": lock_sha256(s),
            "cli_tree": tree_digest(stage / "node_modules", cli_files), "cli_files": cli_files,
            "browser": {"version": bversion, "reported": p.stdout.strip(), "path": exe.relative_to(stage).as_posix(),
                        "root": broot.relative_to(stage).as_posix(), "exe_sha256": sha256_file(exe), "tree": tree_digest(broot, br_files), "files": br_files,
                        "pin_basis": "trust-on-first-use (upstream publishes no checksums)"},
            "node": subprocess.run([_node(), "--version"], capture_output=True, text=True).stdout.strip(),
            "installed": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "offline_install": offline,
        }
        (stage / STAMP).write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        if d.exists():
            old = d.with_name(f"{d.name}.old-{os.getpid()}-{time.monotonic_ns()}")
            d.rename(old)
            shutil.rmtree(old, ignore_errors=True)
        stage.rename(d)
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
    ident = identity(s, full=True)
    if not ident["ok"]:
        raise AetherError(f"HyperFrames runtime failed verification right after provisioning: {ident['problem']}")
    log(f"HyperFrames {ident['version']} runtime provisioned at {d}: CLI tree {rec['cli_tree']['files']} files "
        f"{rec['cli_tree']['sha256'][:12]}, browser {bversion} {rec['browser']['tree']['sha256'][:12]}")
    return ident
