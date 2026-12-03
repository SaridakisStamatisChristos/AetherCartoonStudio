"""License inventory of the ACTUAL dependency graph (A6). Regenerate after any pin change:

    .venv/Scripts/python.exe scripts/license_inventory.py   # writes docs/LICENSES.md

Sources: packaging/hyperframes/package-lock.json (the locked HyperFrames CLI graph, every package's declared license),
the installed Python distributions of this environment (runtime vs dev from requirements*.txt), and the native tools,
models and checkouts pinned in aether.lock.json. Declared licenses are reported as the packages declare them; where a
package declares nothing, the override below names its upstream licence file. This is an engineering inventory, not
legal advice; open questions for the owner are listed at the end of the generated file.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OVERRIDES = {  # package metadata carries no licence field; value from the upstream repository's LICENSE file
    "kokoro-onnx": "MIT (upstream LICENSE, thewh1teagle/kokoro-onnx)",
    "espeakng-loader": "MIT wrapper (upstream LICENSE, thewh1teagle/espeakng-loader); bundles espeak-ng: GPL-3.0-or-later",
}
NON_PERMISSIVE = re.compile(r"GPL|AGPL|LGPL|SSPL|EUPL|MPL|CDDL|EPL|BUSL|proprietary|standard-license", re.I)


def _req_names(path: Path) -> set:
    if not path.is_file():
        return set()
    return {re.split(r"[=<>!~\[; ]", ln.strip(), maxsplit=1)[0].lower().replace("_", "-")
            for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith(("#", "-"))}


def python_rows() -> list[dict]:
    runtime, dev = _req_names(ROOT / "requirements.txt"), _req_names(ROOT / "requirements-dev.txt")
    rows = []
    for d in metadata.distributions():
        m = d.metadata
        name = m["Name"]
        if not name:
            continue
        key = name.lower().replace("_", "-")
        lic = OVERRIDES.get(key) or (m.get("License-Expression") or "").strip()
        if not lic:
            raw = (m.get("License") or "").strip()
            lic = raw.splitlines()[0][:80] if raw and len(raw) < 120 else ""
        if not lic:
            lic = "; ".join(c.split("::")[-1].strip() for c in (m.get_all("Classifier") or []) if c.startswith("License ::")) or "UNDECLARED"
        role = "tooling" if key in ("pip", "setuptools", "wheel") else ("dev/test" if key in dev and key not in runtime else
                                                                         ("direct" if key in runtime else "transitive"))
        # Provisioned locally for the external character-engine qualification;
        # it is not a dependency in Studio's production requirements graph.
        if key == "pillow" and key not in runtime:
            role = "qualification tooling"
        rows.append({"name": name, "version": d.version, "license": lic, "role": role})
    return sorted(rows, key=lambda r: (r["role"] == "dev/test", r["role"] == "tooling", r["name"].lower()))


def npm_rows() -> list[dict]:
    lock = json.loads((ROOT / "packaging" / "hyperframes" / "package-lock.json").read_text(encoding="utf-8"))
    rows = []
    for path, e in lock["packages"].items():
        if not path:
            continue
        name = path.split("node_modules/")[-1]
        plat = e.get("os") or e.get("cpu")
        rows.append({"name": name, "version": e.get("version"), "license": e.get("license", "UNDECLARED"),
                     "optional": bool(e.get("optional")), "platform": "/".join(e.get("os", []) + e.get("cpu", [])) if plat else ""})
    return sorted(rows, key=lambda r: r["name"])


def native_rows(lock: dict) -> list[dict]:
    csb = lock["dependencies"]["character-skill-build"]
    ff = lock["ffmpeg"]
    return [
        {"name": "character-skill-build (fork)", "pin": csb["commit"][:12], "license": "MIT",
         "use": "External pinned fork: scene compiler, SVG rigs, Foundry and mouth cues. Original notices preserved; not redistributed here."},
        {"name": "GSAP (vendored in character-skill-build)", "pin": "3.15.1", "license": "GreenSock Standard License (gsap.com/standard-license), not OSI",
         "use": "Runs inside every composition and therefore inside the renderer. Separate terms."},
        {"name": "HyperFrames CLI (npm `hyperframes`)", "pin": lock["hyperframes_cli"], "license": "Apache-2.0",
         "use": "Locked runtime in tools/hyperframes (npm ci from packaging/hyperframes); transitive graph below."},
        {"name": "chrome-headless-shell (Chrome for Testing)", "pin": "152.0.7977.30 (pinned by the HyperFrames CLI)",
         "license": "Chromium BSD-3-Clause + bundled third-party licences (LICENSE.headless_shell next to the binary)",
         "use": "Frame capture browser, provisioned by `aether install-renderer`; digest stamped (trust-on-first-use)."},
        {"name": "FFmpeg", "pin": f"{ff['version']} (Windows: gyan.dev essentials; Linux: BtbN static gpl)",
         "license": "GPL-3.0-or-later builds (LGPL core + GPL parts such as libx264)",
         "use": "Executed as a separate program; provisioned by `aether install-ffmpeg` into tools/ffmpeg."},
        {"name": "Kokoro-82M v1.0 model + voices (ONNX export)", "pin": "SHA-256 in aether.lock.json", "license": "Apache-2.0",
         "use": "Speech synthesis weights in models/kokoro (not committed)."},
        {"name": "Rhubarb Lip Sync (optional)", "pin": lock["rhubarb"]["version"], "license": lock["rhubarb"]["license"],
         "use": "Executed as a separate program; tools/rhubarb (not committed)."},
        {"name": "Node.js", "pin": ">= 22 (user-installed)", "license": "MIT (+ bundled third-party)", "use": "Runs the HyperFrames CLI."},
        {"name": "Python", "pin": "3.11 (user-installed)", "license": "PSF-2.0", "use": "Engine runtime."},
        {"name": "Google Chrome / Chromium (system)", "pin": "user-installed", "license": "Google Chrome Terms of Service / Chromium BSD",
         "use": "Scene timing by the character compiler (tools/chrome_run.py)."},
    ]


def render() -> str:
    from aethercartoon.config import load_lock

    lock = load_lock()
    py, npm, nat = python_rows(), npm_rows(), native_rows(lock)
    out = ["# Licence inventory (generated)", "",
           "Generated by `scripts/license_inventory.py` from the locked graphs; do not edit by hand. Engineering inventory, "
           "not legal advice. Summary and distribution posture: `THIRD_PARTY_NOTICES.md`.", "",
           "## Native tools, models and checkouts (aether.lock.json)", "", "| Component | Pin | Licence | Use |", "|---|---|---|---|"]
    out += [f"| {r['name']} | {r['pin']} | {r['license']} | {r['use']} |" for r in nat]
    counts = Counter(r["license"] for r in npm)
    flagged = [r for r in npm if NON_PERMISSIVE.search(r["license"])]
    out += ["", f"## HyperFrames CLI graph: {len(npm)} packages (packaging/hyperframes/package-lock.json)", "",
            "Licence counts: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()) + ".", "",
            "Packages whose declared licence is not plainly permissive:", ""]
    out += [f"- `{r['name']}` {r['version']}: **{r['license']}**{' (optional, ' + r['platform'] + ')' if r['optional'] else ''}" for r in flagged] or ["- none"]
    out += ["", "<details><summary>All packages</summary>", "", "| Package | Version | Licence | Optional / platform |", "|---|---|---|---|"]
    out += [f"| {r['name']} | {r['version']} | {r['license']} | {(r['platform'] or 'optional') if r['optional'] else ''} |" for r in npm]
    out += ["", "</details>", "", f"## Python distributions in the provisioned environment ({len(py)})", "",
            "| Package | Version | Licence | Role |", "|---|---|---|---|"]
    out += [f"| {r['name']} | {r['version']} | {r['license']} | {r['role']} |" for r in py]
    undeclared = [r["name"] for r in py if r["license"] == "UNDECLARED"] + [r["name"] for r in npm if r["license"] == "UNDECLARED"]
    out += ["", f"Undeclared licences: {undeclared or 'none'}.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    dest = ROOT / "docs" / "LICENSES.md"
    dest.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {dest}")
