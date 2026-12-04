"""DOM probe of a compiled composition (A4): deterministic rig state at chosen times, from headless Chrome.

The probe page script (probe.js) is injected into a disposable copy of a scene's composition; the evidence in the
generation is never modified. Chrome runs with a private profile, background networking disabled and only
file:// access to that copy. The result is the oracle for WHERE each character's mouth/face/body is and WHAT its
rig state is at a time, which visual checks then compare with the rendered pixels. It is not a pixel oracle by
itself: it tells us what the composition intends, not what the renderer produced.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import AetherError
from .util import TIMEOUT_SCALE, kill_tree

PROBE_JS = Path(__file__).with_name("probe.js")
REGISTRY_JS = Path(__file__).with_name("probe_registry.js")
RUNTIME_TAG = '<script src="character.slim.js"></script>'
TIMEOUT = 180          # seconds per scene, scaled by AETHER_TIMEOUT_SCALE
PRE_RE = re.compile(r'<pre id="aether-probe">(.*?)</pre>', re.S)


class ProbeError(AetherError):
    pass


def _chrome_args(chrome: str, profile: Path, url: str, width: int, height: int, offline: bool) -> list[str]:
    args = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-extensions",
            "--disable-default-apps", "--mute-audio", "--allow-file-access-from-files", f"--user-data-dir={profile}",
            f"--window-size={width},{height}", "--virtual-time-budget=60000", "--dump-dom"]
    if offline:
        args += ["--proxy-server=127.0.0.1:9", "--proxy-bypass-list=<-loopback>"]
    return [*args, url]


def probe_composition(comp: Path, times: list[float], *, chrome: str | None, pose: bool = False, offline: bool = True, framing: bool = False) -> dict:
    """Seek the composition in `comp` (a folder with index.html and its runtime files) to each time; return the probe JSON."""
    if not chrome:
        raise ProbeError("no Chrome/Chromium found (set CHROME): the DOM probe cannot run")
    comp = Path(comp)
    if not (comp / "index.html").is_file():
        raise ProbeError(f"{comp}: no index.html")
    with tempfile.TemporaryDirectory(prefix="aether-probe-", ignore_cleanup_errors=True) as tmp:
        work, profile = Path(tmp) / "comp", Path(tmp) / "profile"
        shutil.copytree(comp, work)
        page = (work / "index.html").read_text(encoding="utf-8")
        if "</body>" not in page:
            raise ProbeError(f"{comp / 'index.html'}: no </body>")
        cfg = json.dumps({"times": [round(float(t), 6) for t in times], "pose": bool(pose), "framing": bool(framing)})
        (work / "aether-probe.js").write_text(PROBE_JS.read_text(encoding="utf-8"), encoding="utf-8")
        inject = f'<script>window.__AETHER_PROBE = {cfg};</script>\n<script src="aether-probe.js"></script>\n'
        idx = page.rfind("</body>")
        page = page[:idx] + inject + page[idx:]
        if RUNTIME_TAG in page:              # A8 / NEW-A8-04: rig registry before the composition's own script
            (work / "aether-registry.js").write_text(REGISTRY_JS.read_text(encoding="utf-8"), encoding="utf-8")
            k = page.index(RUNTIME_TAG) + len(RUNTIME_TAG)
            page = page[:k] + '\n  <script src="aether-registry.js"></script>' + page[k:]
        (work / "index.html").write_text(page, encoding="utf-8")
        url = (work / "index.html").resolve().as_uri()
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        # stdout through a pipe read to EOF: EOF arrives only after every Chrome helper process (which inherit the
        # handle) has exited, so nothing still holds files in the temporary folder when it is removed.
        proc = subprocess.Popen(_chrome_args(chrome, profile, url, 1920, 1080, offline), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                stdin=subprocess.DEVNULL, **kw)
        try:
            raw, _ = proc.communicate(timeout=TIMEOUT * TIMEOUT_SCALE)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            proc.communicate()
            raise ProbeError(f"DOM probe timed out after {TIMEOUT * TIMEOUT_SCALE:.0f}s ({comp.name})") from None
        except BaseException:
            kill_tree(proc)
            raise
        text = raw.decode("utf-8", errors="replace")
    m = PRE_RE.search(text)
    if not m:
        raise ProbeError(f"DOM probe produced no result for {comp.name} (Chrome exit {proc.returncode})")
    try:
        res = json.loads(html.unescape(m.group(1)))
    except ValueError as exc:
        raise ProbeError(f"DOM probe result unreadable for {comp.name}: {exc}") from None
    if not res.get("ok"):
        raise ProbeError(f"DOM probe failed in {comp.name}: {str(res.get('error'))[:300]}")
    if len(res.get("samples", [])) != len(times):
        raise ProbeError(f"DOM probe returned {len(res.get('samples', []))} samples for {len(times)} times ({comp.name})")
    # The compiler writes a character's host element id as its cast name with '_' -> '-' (dr_lee -> #dr-lee).
    # Cast names never contain '-' (screenplay.NAME_RE), so the reverse mapping is unambiguous.
    for seq in res.get("sequences", []):
        if seq.get("host"):
            seq["host"] = cast_name(seq["host"])
    for r in res.get("rigs") or []:
        if r.get("host"):
            r["host"] = cast_name(r["host"])
    for r in res.get("foundryRigs") or []:
        if r.get("host"):
            r["host"] = cast_name(r["host"])
    for r in res.get("mechanicalRigs") or []:
        if r.get("host"):
            r["host"] = cast_name(r["host"])
    for sample in res["samples"]:
        for c in sample.get("chars", []):
            if c.get("host"):
                c["host"] = cast_name(c["host"])
        for c in sample.get("mechanical", []):
            if c.get("host"):
                c["host"] = cast_name(c["host"])
        for c in sample.get("framing", []):
            if c.get("host"):
                c["host"] = cast_name(c["host"])
    return res


def cast_name(host_id: str) -> str:
    return host_id.replace("-", "_")
