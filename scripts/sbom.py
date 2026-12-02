"""CycloneDX 1.5 SBOM of the pinned dependency set (A10). Offline and deterministic: same inputs, same bytes.

    .venv/Scripts/python.exe scripts/sbom.py            # writes docs/sbom/aethercartoonstudio.cdx.json
    .venv/Scripts/python.exe scripts/sbom.py --check    # exit 1 if the committed file is stale

Sources (no network): requirements*.txt (exact pins + pip SHA-256 hashes), packaging/hyperframes/package-lock.json
(the locked renderer graph, sha512 integrity), aether.lock.json (native tools, models, pinned checkouts), and licence
fields from scripts/license_inventory.py (installed Python metadata + overrides, npm declared licences). No timestamp;
the serial number is derived from the content. Licences are reported as declared; this is not legal advice.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import license_inventory as L  # noqa: E402

OUT = ROOT / "docs" / "sbom" / "aethercartoonstudio.cdx.json"


def _pins(path: Path) -> dict[str, dict]:
    """name -> {"version", "hashes"} from a hash-pinned requirements file."""
    out, cur = {}, None
    for ln in path.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        m = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s\\]+)", s)
        if m:
            cur = m[1].lower().replace("_", "-")
            out[cur] = {"name": m[1], "version": m[2], "hashes": []}
        h = re.search(r"--hash=sha256:([0-9a-f]{64})", s)
        if h and cur:
            out[cur]["hashes"].append(h[1])
    return out


def _lic(name: str | None) -> list:
    return [{"license": {"name": name}}] if name and name != "UNDECLARED" else []


def python_components() -> list[dict]:
    lic = {r["name"].lower().replace("_", "-"): r["license"] for r in L.python_rows()}
    runtime, dev = _pins(ROOT / "requirements.txt"), _pins(ROOT / "requirements-dev.txt")
    comps = []
    for key, p in sorted({**dev, **runtime}.items()):
        scope = "required" if key in runtime else "excluded"           # excluded: test-only, not part of a production
        comps.append({"type": "library", "bom-ref": f"pypi:{key}@{p['version']}", "name": p["name"], "version": p["version"],
                      "scope": scope, "purl": f"pkg:pypi/{key}@{p['version']}", "licenses": _lic(lic.get(key)),
                      "properties": [{"name": "aether:pip-sha256", "value": h} for h in p["hashes"]]})
    return comps


def npm_components() -> list[dict]:
    lock = json.loads((ROOT / "packaging" / "hyperframes" / "package-lock.json").read_text(encoding="utf-8"))
    comps = []
    for path, e in sorted(lock["packages"].items()):
        if not path:
            continue
        name, ver = path.split("node_modules/")[-1], e.get("version")
        c = {"type": "library", "bom-ref": f"npm:{path}@{ver}", "name": name, "version": ver,
             "scope": "optional" if e.get("optional") else "required",
             "purl": f"pkg:npm/{name.replace('@', '%40')}@{ver}", "licenses": _lic(e.get("license"))}
        integ = e.get("integrity", "")
        if integ.startswith("sha512-"):
            c["hashes"] = [{"alg": "SHA-512", "content": base64.b64decode(integ[7:]).hex()}]
        plat = "/".join(e.get("os", []) + e.get("cpu", []))
        if plat:
            c["properties"] = [{"name": "aether:platform", "value": plat}]
        comps.append(c)
    return comps


def native_components(lock: dict) -> list[dict]:
    rows = {r["name"]: r for r in L.native_rows(lock)}
    comps = []

    def add(ref, name, version, lic, desc, hashes=(), props=()):
        c = {"type": "application", "bom-ref": ref, "name": name, "version": version, "scope": "required",
             "licenses": _lic(lic), "description": desc}
        if hashes:
            c["hashes"] = [{"alg": "SHA-256", "content": h} for h in hashes]
        if props:
            c["properties"] = [{"name": k, "value": v} for k, v in props]
        comps.append(c)

    csb = lock["dependencies"]["character-skill-build"]
    add("git:character-skill-build", "character-skill-build", csb["commit"], "MIT", rows["character-skill-build (fork)"]["use"],
        props=[("aether:commit", csb["commit"])])
    hf = lock["dependencies"].get("hyperframes", {})
    if hf.get("commit"):
        add("git:hyperframes", "hyperframes (source fork, optional, development only)", hf["commit"], "Apache-2.0",
            "Not the production renderer; pinned for reference.", props=[("aether:commit", hf["commit"])])
    g = rows["GSAP (vendored in character-skill-build)"]
    add("vendored:gsap", "GSAP", g["pin"], g["license"], g["use"])
    add("npm-root:hyperframes", "hyperframes (CLI, production renderer)", lock["hyperframes_cli"], "Apache-2.0",
        rows["HyperFrames CLI (npm `hyperframes`)"]["use"])
    ch = rows["chrome-headless-shell (Chrome for Testing)"]
    add("browser:chrome-headless-shell", "chrome-headless-shell", "152.0.7977.30", ch["license"], ch["use"])
    ff = lock["ffmpeg"]
    for plat, spec in sorted(ff["platforms"].items()):
        add(f"tool:ffmpeg:{plat}", f"FFmpeg ({plat})", ff["version"], rows["FFmpeg"]["license"], rows["FFmpeg"]["use"],
            hashes=[spec["archive_sha256"]], props=[("aether:archive-url", spec.get("url", ""))])
    rh = lock["rhubarb"]
    for plat, spec in sorted(rh["platforms"].items()):
        add(f"tool:rhubarb:{plat}", f"Rhubarb Lip Sync ({plat}, optional)", rh["version"], rh["license"], rows["Rhubarb Lip Sync (optional)"]["use"],
            hashes=[spec["zip_sha256"]], props=[("aether:runtime-sha256", spec.get("runtime_sha256", ""))])
    for key in ("model", "voices"):
        k = lock["kokoro"][key]
        add(f"model:kokoro:{key}", f"Kokoro-82M v1.0 {key} ({k['file']})", "1.0", "Apache-2.0",
            rows["Kokoro-82M v1.0 model + voices (ONNX export)"]["use"], hashes=[k["sha256"]])
    return comps


def build() -> dict:
    lock = json.loads((ROOT / "aether.lock.json").read_text(encoding="utf-8"))
    sys.path.insert(0, str(ROOT))
    from aethercartoon import __version__
    comps = native_components(lock) + python_components() + npm_components()
    body = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": {"type": "application", "bom-ref": "aethercartoonstudio", "name": "AetherCartoonStudio",
                                       "version": __version__, "licenses": _lic("MIT")},
                         "tools": {"components": [{"type": "application", "name": "scripts/sbom.py"}]},
                         "properties": [{"name": "aether:lock-sha256", "value": hashlib.sha256((ROOT / "aether.lock.json").read_bytes()).hexdigest()}]},
            "components": comps}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": f"urn:uuid:{uuid.UUID(digest[:32])}", **body}


def main(argv: list[str]) -> int:
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if "--check" in argv:
        ok = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("sbom up to date" if ok else f"sbom stale: run python scripts/sbom.py ({OUT})")
        return 0 if ok else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    d = json.loads(text)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(d['components'])} components")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
