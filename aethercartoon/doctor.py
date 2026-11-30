"""`aether doctor`: verify the installation against aether.lock.json (A6). Never installs or downloads anything.

Strict (default): every required row must pass, including character-skill-build at the pinned commit with no dirty
relevant files and a HyperFrames runtime that verifies against packaging/hyperframes. --dev reports those two as
warnings (production --dev builds are marked not release-qualified). --quick skips content hashing (models, runtime
trees). --json FILE also writes a dependency snapshot (the toolchain/provenance report used as CI evidence).
"""
from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path

from . import __version__
from .config import Settings
from .util import sha256_file


@dataclass
class Row:
    name: str
    ok: bool
    detail: str
    required: bool = True

    @property
    def status(self) -> str:
        return "ok" if self.ok else ("FAIL" if self.required else "warn")


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """First dotted number in a tool's version line ('ffmpeg version 6.1.1-3ubuntu5' -> (6, 1, 1)); None if absent
    (e.g. git snapshot builds 'N-118000-g...')."""
    m = re.search(r"(?<![\w-])[nv]?(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    return tuple(int(x) for x in m.groups() if x is not None) if m else None


def _at_least(found: tuple | None, minimum: str) -> bool:
    want = tuple(int(x) for x in minimum.split("."))
    return found is not None and found[: len(want)] >= want


def ffmpeg_capabilities(encoders_text: str, filters_text: str) -> tuple[set, set]:
    enc = {m.group(1) for m in re.finditer(r"^\s*[VAS][\w.]{5}\s+(\w[\w-]*)", encoders_text, re.M)}
    fil = {m.group(1) for m in re.finditer(r"^\s*[\w.|]{2,3}\s+(\w[\w-]*)\s+\S+->\S+", filters_text, re.M)}
    return enc, fil


def _run(cmd, timeout=60) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _first_line(cmd) -> str | None:
    p = _run(cmd)
    out = (p.stdout or p.stderr).strip() if p else ""
    return out.splitlines()[0] if p and p.returncode == 0 and out else None


def chrome_starts(chrome: str) -> tuple[bool, str]:
    """The browser the compiler uses must actually start headless (a path that exists is not enough)."""
    with tempfile.TemporaryDirectory(prefix="aether-doctor-chrome-") as prof:
        p = _run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}", "--no-first-run",
                  "--dump-dom", "about:blank"], timeout=60)
    if p is None:
        return False, "did not start within 60 s"
    return (p.returncode == 0 and "<html" in p.stdout.lower()), (f"exit {p.returncode}" if p.returncode else "headless start ok")


def checks(s: Settings, *, quick: bool = False, dev: bool = False) -> tuple[list[Row], dict]:
    rows: list[Row] = []
    snap: dict = {"engine": __version__, "platform": platform.platform(), "machine": platform.machine(),
                  "lock_sha256": sha256_file(s.root / "aether.lock.json")}
    req = s.lock.get("requirements", {})

    py = sys.version.split()[0]
    rows.append(Row("python", py.startswith(req.get("python", "3.11") + "."), f"{py} (lock {req.get('python', '3.11')}.x)"))
    snap["python"] = {"version": py, "executable": sys.executable,
                      "packages": sorted(f"{d.metadata['Name']}=={d.version}" for d in metadata.distributions() if d.metadata["Name"])}

    node = _first_line(["node", "--version"])
    rows.append(Row("node", _at_least(parse_version(node), req.get("node_min", "22")), f"{node or 'not found'} (min {req.get('node_min', '22')})"))
    snap["node"] = node

    ff = req.get("ffmpeg", {})
    ffv = _first_line(["ffmpeg", "-hide_banner", "-version"])
    ffpv = _first_line(["ffprobe", "-hide_banner", "-version"])
    snap["ffmpeg"] = {"version": ffv, "ffprobe": ffpv, "path": shutil.which("ffmpeg")}
    if not ffv or not ffpv:
        rows.append(Row("ffmpeg", False, "ffmpeg/ffprobe not found (Windows: winget install --id Gyan.FFmpeg -e; Linux: see docs/PROVISIONING.md)"))
    else:
        found = parse_version(ffv)
        version_ok = found is None or _at_least(found, ff.get("min_version", "6.0"))
        enc_p, fil_p = _run(["ffmpeg", "-hide_banner", "-encoders"]), _run(["ffmpeg", "-hide_banner", "-filters"])
        enc, fil = ffmpeg_capabilities(enc_p.stdout if enc_p else "", fil_p.stdout if fil_p else "")
        miss = sorted(set(ff.get("encoders", [])) - enc) + sorted(set(ff.get("filters", [])) - fil)
        snap["ffmpeg"].update(missing=miss, version_parsed=found)
        rows.append(Row("ffmpeg", version_ok and not miss,
                        f"{ffv.replace('ffmpeg version ', '').split(' Copyright')[0][:60]}"
                        + ("" if version_ok else f" < min {ff.get('min_version')}") + (f"; missing {miss}" if miss else
                                                                                       f"; {len(ff.get('encoders', []))} encoders + {len(ff.get('filters', []))} filters present")))
        if found is None:
            rows.append(Row("  ffmpeg version", False, "unversioned (snapshot) build: capabilities checked, version not", required=False))
        from . import ffmpeg_tool

        pin = ffmpeg_tool.identity(s, full=not quick)
        in_use = shutil.which("ffmpeg")
        pinned_in_use = pin["pinned"] and pin.get("dir") and Path(in_use or "").resolve().is_relative_to(Path(pin["dir"]).resolve())
        snap["ffmpeg"]["pin"] = {**pin, "in_use": in_use, "pinned_in_use": bool(pinned_in_use)}
        rows.append(Row("  pinned build", bool(pinned_in_use),
                        f"FFmpeg {pin['version']} {'verified and in use' if pinned_in_use else (pin['problem'] or 'installed but not first on PATH')}"
                        + ("" if pinned_in_use else f" (using {in_use})"), required=False))

    chrome = s.chrome()
    if chrome:
        started, how = chrome_starts(chrome)
        rows.append(Row("chrome", started, f"{chrome}: {how}"))
        snap["chrome"] = {"path": chrome, "sha256": None if quick else sha256_file(chrome), "starts": started}
    else:
        rows.append(Row("chrome", False, "not found: install Google Chrome or set CHROME"))
    if sys.platform == "win32":
        sh_ok = (Path(s.env()["PATH"].split(";")[-1]) / "sh.exe").is_file() or bool(shutil.which("sh"))
        rows.append(Row("git sh", sh_ok, "Git for Windows sh.exe (used by tools/chrome.sh)"))

    commit = s.char_commit()
    rows.append(Row("character-skill-build", bool(commit), f"{s.char_root} @ {commit[:12] if commit else '-'}"))
    if commit:
        from .provenance import csb_fingerprint

        fp = csb_fingerprint(s.char_root)
        snap["character_skill_build"] = fp
        rows.append(Row("  pinned commit", commit == s.char_commit_pinned, f"lock {s.char_commit_pinned[:12]}", required=not dev))
        rows.append(Row("  clean", not fp["dirty"], "no uncommitted relevant changes" if not fp["dirty"] else f"dirty: {fp['dirty'][:5]}", required=not dev))

    snap["kokoro"] = {}
    for key in ("model", "voices"):
        spec = s.lock["kokoro"][key]
        p = s.models_dir / spec["file"]
        digest = None if quick or not p.is_file() else sha256_file(p)
        good = p.is_file() and (quick or digest == spec["sha256"])
        snap["kokoro"][key] = {"path": str(p), "sha256": digest, "expected": spec["sha256"]}
        why = "" if good else (" missing: run install.ps1 / provision-linux.sh" if not p.is_file() else f" SHA-256 {digest[:12]} != lock {spec['sha256'][:12]}")
        rows.append(Row(f"kokoro {key}", good, f"{p}{' (sha256 verified)' if good and not quick else ''}{why}"))
    try:
        import kokoro_onnx  # noqa: F401
        import onnxruntime

        rows.append(Row("kokoro-onnx", True, f"onnxruntime {onnxruntime.__version__}, CPU provider {'CPUExecutionProvider' in onnxruntime.get_available_providers()}"))
    except ImportError as exc:
        rows.append(Row("kokoro-onnx", False, f"{exc} (run install.ps1)"))

    from . import lipsync, renderer

    ident = lipsync.identify(s)
    sel = lipsync.select("auto", ident)
    rh = ((f"{ident['version'] or '?'} via {ident['origin']}, " + ("pinned build verified" if ident["pinned"] else ident["problem"])) if ident
          else ("not installed (optional): aether install-rhubarb" if lipsync.platform_tag() else "no pinned build for this platform (optional)"))
    rows.append(Row("rhubarb (optional)", bool(ident and ident["pinned"]), rh, required=False))
    rows.append(Row("  lipsync auto ->", True, sel.selected + (f" (fallback: {sel.fallback})" if sel.fallback else ""), required=False))
    snap["lipsync"] = {"auto": sel.selected, "fallback": sel.fallback, "rhubarb": ident}

    rend = renderer.identity(s, full=not quick)
    snap["renderer"] = rend
    if rend["ok"]:
        b = rend["browser"]
        detail = (f"{rend['dir']} lock {rend['lock_sha256'][:12]}, CLI tree {rend['cli_tree']['sha256'][:12]}"
                  f"{'' if quick else ' (re-hashed)'}, browser chrome-headless-shell {b['version']} {b['tree']['sha256'][:12]}")
    else:
        detail = rend["problem"]
    rows.append(Row(f"hyperframes {s.hyperframes_version}", rend["ok"], detail, required=not dev or "not installed" in (detail or "")))
    snap["rows"] = [asdict(r) | {"status": r.status} for r in rows]
    snap["pass"] = all(r.ok or not r.required for r in rows)
    snap["mode"] = "dev" if dev else "strict"
    snap["quick"] = quick
    return rows, snap


def main(s: Settings, *, quick: bool, dev: bool, json_path: str | None) -> int:
    rows, snap = checks(s, quick=quick, dev=dev)
    tag = ", ".join(t for t, on in (("offline", s.offline), ("dev", dev), ("quick", quick)) if on)
    print(f"AetherCartoon Studio {__version__} doctor{f' ({tag})' if tag else ''}")
    for r in rows:
        print(f"  {r.status:<4} {r.name:<22} {r.detail}")
    if json_path:
        Path(json_path).parent.mkdir(parents=True, exist_ok=True)
        Path(json_path).write_text(json.dumps(snap, indent=2, default=str), encoding="utf-8")
    return 0 if snap["pass"] else 1
