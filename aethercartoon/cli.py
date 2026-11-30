"""Command line: python -m aethercartoon <command>  (or .\\aether.ps1 <command> on Windows).

  produce  SCREENPLAY [--width W --height H --fps N --quality Q --lipsync B --out DIR --force --offline --dry-run --no-verify]
  batch    PATH...    produce every *.screenplay.json given (files or folders); continue past failures
  verify   OUT_DIR    re-run the acceptance checks on a produced film
  tts      --text T --voice V --out F.wav [--speed S --lang L]
  voices   list Kokoro voices
  cast     list the character library
  doctor   check tools, pins, models and the npm cache (with --offline: what an offline run needs)
  install-rhubarb [--from-zip F]  provision the pinned Rhubarb Lip Sync (optional; checksum-verified, explicit)
  install-renderer [--offline] [--force]  provision the locked HyperFrames runtime + its pinned browser (explicit)

No command calls an LLM or a paid/cloud service.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .config import AetherError, Settings
from .screenplay import LIPSYNC_BACKENDS
from .util import sha256_file


def _settings(a) -> Settings:
    s = Settings(offline=getattr(a, "offline", False))
    if getattr(a, "char_root", None):
        s.char_root = Path(a.char_root)
    s.asset_roots += [Path(p) for p in (getattr(a, "asset_root", None) or [])]
    return s


def cmd_produce(a) -> int:
    from . import screenplay
    from .pipeline import Producer

    s = _settings(a)
    plan = screenplay.load(a.screenplay, s, {"width": a.width, "height": a.height, "fps": a.fps, "quality": a.quality,
                                                    "lipsync": a.lipsync})
    # Verification runs inside produce, on the private candidate, BEFORE anything is published (A3 / INV-04).
    manifest = Producer(s, force=a.force, dry_run=a.dry_run, mode="dev" if a.dev else "strict",
                        verify=not a.no_verify).produce(plan, Path(a.out) if a.out else None)
    if a.dry_run:
        return 0
    state = manifest["published"]["state"]
    if state == "unverified":
        print("note: --no-verify result kept under unverified/ and NOT published (CURRENT.json unchanged)")
    return {"verified": 0, "unverified": 0, "failed": 2}[state]


def cmd_batch(a) -> int:
    files = []
    for p in map(Path, a.paths):
        files += sorted(p.rglob("*.screenplay.json")) if p.is_dir() else [p]
    if not files:
        raise AetherError("batch: no *.screenplay.json found")
    from . import screenplay

    results, owners = [], {}
    for f in files:
        print(f"\n=== {f}")
        t = time.perf_counter()
        ns = argparse.Namespace(**{**vars(a), "screenplay": str(f), "out": None})
        try:
            film_id = screenplay.load(f, _settings(a)).id          # validate first: one bad file never stops the batch
            if film_id in owners:
                raise AetherError(f"film id {film_id!r} is also produced by {owners[film_id]}; ids must be unique in a batch")
            owners[film_id] = str(f)
            code = cmd_produce(ns)
        except AetherError as exc:
            print(f"error: {exc}", file=sys.stderr)
            code = 1
        except Exception as exc:  # noqa: BLE001 - isolate unexpected failures per item, report, continue
            print(f"error: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
            code = 1
        results.append({"screenplay": str(f), "exit": code, "seconds": round(time.perf_counter() - t, 1)})
    print("\nbatch summary:")
    for r in results:
        print(f"  {'OK  ' if r['exit'] == 0 else 'FAIL'} {r['seconds']:7.1f}s  {r['screenplay']}")
    return 0 if all(r["exit"] == 0 for r in results) else 1


def cmd_status(a) -> int:
    from .publish import POINTER

    root = Path(a.out_dir)
    pointer = root / POINTER
    print(f"current: {json.loads(pointer.read_text(encoding='utf-8'))['generation'] if pointer.is_file() else '(nothing published)'}")
    for sub in ("generations", "failed", "unverified", ".candidates"):
        items = sorted(p.name for p in (root / sub).glob("*")) if (root / sub).is_dir() else []
        print(f"{sub + ':':<13} {len(items)}" + (f"  latest {items[-1]}" if items else ""))
    return 0


def cmd_verify(a) -> int:
    from .screenplay import load_library
    from .verify import summary, verify_film

    report = verify_film(Path(a.out_dir), load_library(_settings(a)), write=False)
    print(summary(report) if not a.json else json.dumps(report, indent=2))
    return 0 if report["pass"] else 2


def cmd_tts(a) -> int:
    from .tts import SpeechEngine

    eng = SpeechEngine(_settings(a))
    clip = eng.speak(a.text, a.voice, a.speed, a.lang)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clip.path, a.out)
    print(json.dumps({**clip.meta, "path": str(Path(a.out).resolve()), "cached": clip.cached}))
    return 0


def cmd_voices(a) -> int:
    from .tts import SpeechEngine

    eng = SpeechEngine(_settings(a))
    print(f"provider: {eng.provider()}")
    print("\n".join(v for v in eng.voices() if a.all or v[:2] in ("af", "am", "bf", "bm")))
    return 0


def cmd_cast(a) -> int:
    from .screenplay import load_library

    for name, c in load_library(_settings(a)).items():
        print(f"  {name:<10} rig={c.get('rig') or c.get('species') or 'narrator':<9} voice={c.get('voice') or '-':<11} {c.get('description', '')}")
    return 0


def _ver(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return (p.stdout or p.stderr).strip().splitlines()[0] if p.returncode == 0 and (p.stdout or p.stderr).strip() else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def cmd_doctor(a) -> int:
    s = _settings(a)
    rows, ok = [], True

    def row(name, good, detail, required=True):
        nonlocal ok
        ok &= good or not required
        rows.append(f"  {'ok  ' if good else ('FAIL' if required else 'warn')} {name:<22} {detail}")

    row("python", sys.version_info[:2] >= (3, 10), sys.version.split()[0])
    for tool in ("ffmpeg", "ffprobe"):
        v = _ver([tool, "-version"])
        row(tool, bool(v), v or "not found: winget install --id Gyan.FFmpeg -e")
    node = _ver(["node", "--version"])
    row("node", bool(node), node or "not found: install Node.js 22+")
    row("chrome", bool(s.chrome()), s.chrome() or "not found: install Google Chrome or set CHROME")
    if sys.platform == "win32":
        row("git sh", (Path(s.env()["PATH"].split(";")[-1]) / "sh.exe").is_file() or bool(shutil.which("sh")), "Git for Windows sh.exe (used by tools/chrome.sh)")
    commit = s.char_commit()
    row("character-skill-build", bool(commit), f"{s.char_root} @ {commit[:12] if commit else '-'}")
    row("  pinned commit", commit == s.char_commit_pinned, f"lock {s.char_commit_pinned[:12]}", required=False)
    for key in ("model", "voices"):
        spec = s.lock["kokoro"][key]
        p = s.models_dir / spec["file"]
        good = p.is_file() and (a.quick or sha256_file(p) == spec["sha256"])
        row(f"kokoro {key}", good, f"{p}{'' if a.quick else ' (sha256 verified)' if good else ' missing or hash mismatch: run install.ps1'}")
    try:
        import kokoro_onnx  # noqa: F401
        import onnxruntime

        row("kokoro-onnx", True, f"onnxruntime {onnxruntime.__version__}, providers {onnxruntime.get_available_providers()}")
    except ImportError as exc:
        row("kokoro-onnx", False, f"{exc} (run install.ps1)")
    from . import lipsync

    ident = lipsync.identify(s)
    sel = lipsync.select("auto", ident)
    rh_detail = (f"{ident['version'] or '?'} via {ident['origin']}, " + ("pinned build verified" if ident["pinned"] else ident["problem"])) if ident         else ("not installed (optional): aether install-rhubarb" if lipsync.platform_tag() else "no pinned build for this platform (optional)")
    row("rhubarb (optional)", bool(ident and ident["pinned"]), rh_detail, required=False)
    row("  lipsync auto ->", True, sel.selected + (f" (fallback: {sel.fallback})" if sel.fallback else ""), required=False)
    from . import renderer

    # Never installs or fetches anything (v0.1 ran `npx --yes`, which could download the CLI in the background).
    rend = renderer.identity(s, full=not a.quick)
    if rend["ok"]:
        b = rend["browser"]
        detail = (f"{rend['dir']} lock {rend['lock_sha256'][:12]}, CLI tree {rend['cli_tree']['sha256'][:12]}"
                  f"{'' if a.quick else ' (re-hashed)'}, browser chrome-headless-shell {b['version']} {b['tree']['sha256'][:12]}")
    else:
        detail = rend["problem"]
    row(f"hyperframes {s.hyperframes_version}", rend["ok"], detail)
    print(f"AetherCartoon Studio {__version__} doctor{' (offline)' if s.offline else ''}\n" + "\n".join(rows))
    return 0 if ok else 1


def cmd_install_rhubarb(a) -> int:
    from . import lipsync

    lipsync.install(_settings(a), Path(a.from_zip) if a.from_zip else None)
    return 0


def cmd_install_renderer(a) -> int:
    from . import renderer

    renderer.install(_settings(a), offline=a.offline, force=a.force)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="aethercartoon", description="Local, LLM-free cartoon production engine.")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--char-root", help="character-skill-build checkout (default: AETHER_CHAR_ROOT or ~/character-skill-build)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def render_opts(p):
        p.add_argument("--width", type=int)
        p.add_argument("--height", type=int)
        p.add_argument("--fps", type=int)
        p.add_argument("--quality", choices=["draft", "looks", "standard", "high", "delivery"])
        p.add_argument("--lipsync", choices=list(LIPSYNC_BACKENDS),
                       help="mouth-cue backend (default: the screenplay's output.lipsync, else auto = pinned Rhubarb if installed, "
                            "otherwise spectral; the choice and any fallback are recorded). rhubarb: fail if it is missing")
        p.add_argument("--force", action="store_true", help="read no cache at any stage (speech, compile, render, normalize, film); publish fresh validated results")
        p.add_argument("--dev", action="store_true", help="allow an unpinned/dirty character-skill-build; output is marked not release-qualified")
        p.add_argument("--asset-root", action="append", metavar="DIR", help="extra trusted folder for screenplay images (repeatable)")
        p.add_argument("--offline", action="store_true", help="no network: npm cache only, proxies blocked, compositions audited")
        p.add_argument("--dry-run", action="store_true", help="speech + compile only")
        p.add_argument("--no-verify", action="store_true")

    p = sub.add_parser("produce", help="screenplay -> verified film")
    p.add_argument("screenplay")
    p.add_argument("--out", help="output folder (default outputs/<film id>)")
    render_opts(p)
    p.set_defaults(fn=cmd_produce)

    p = sub.add_parser("batch", help="produce many screenplays")
    p.add_argument("paths", nargs="+")
    render_opts(p)
    p.set_defaults(fn=cmd_batch)

    p = sub.add_parser("status", help="show the published generation and kept candidates of a film folder")
    p.add_argument("out_dir")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("verify", help="acceptance checks on a produced film")
    p.add_argument("out_dir")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("tts", help="one line of Kokoro speech")
    p.add_argument("--text", required=True)
    p.add_argument("--voice", default="af_heart")
    p.add_argument("--out", required=True)
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--lang", default="en-us")
    p.set_defaults(fn=cmd_tts)

    p = sub.add_parser("voices", help="list Kokoro voices")
    p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_voices)

    sub.add_parser("cast", help="list the character library").set_defaults(fn=cmd_cast)

    p = sub.add_parser("doctor", help="check the installation")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--quick", action="store_true", help="skip model hashing")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("install-rhubarb", help="provision the pinned Rhubarb Lip Sync build (optional; explicit online step)")
    p.add_argument("--from-zip", metavar="FILE", help="use an already downloaded release archive (verified against the pin; no network)")
    p.set_defaults(fn=cmd_install_rhubarb)

    p = sub.add_parser("install-renderer", help="provision the locked HyperFrames runtime and its pinned browser (explicit online step)")
    p.add_argument("--offline", action="store_true", help="use only the npm cache and an existing chrome-headless-shell download")
    p.add_argument("--force", action="store_true", help="reinstall even if the current install verifies")
    p.set_defaults(fn=cmd_install_renderer)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except AetherError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted: completed stages are cached; rerun the same command to resume", file=sys.stderr)
        return 130
