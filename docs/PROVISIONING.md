# Provisioning (online, once) and production (offline-capable)

Since A6, everything a production executes is provisioned explicitly, pinned in `aether.lock.json` /
`packaging/hyperframes/package-lock.json`, verified, and never fetched or upgraded during production.
`aether doctor` checks the result and never installs anything.

## What gets provisioned

| Step | Command (run by the installers) | Pin and verification | Location (git-ignored) |
|---|---|---|---|
| Python packages | `pip install -r requirements.txt` (+ `requirements-dev.txt`), `pip check` | exact versions | `.venv/` |
| Character compiler | `git clone` + `checkout <commit>` (only if absent; an existing checkout is never changed) | commit in `aether.lock.json`; doctor FAILs strict on another commit or dirty relevant files | `~/character-skill-build` or `AETHER_CHAR_ROOT` |
| FFmpeg | `aether install-ffmpeg [--from-archive FILE]` | archive size + SHA-256 from the upstream release, checked **before** extracting; binary digests stamped | `tools/ffmpeg/9.0.2-<platform>/` (first on `PATH`) |
| Kokoro model + voices | download | SHA-256 | `models/kokoro/` |
| HyperFrames runtime | `aether install-renderer [--offline] [--force]` | `npm ci --ignore-scripts` from the committed lock (sha512 integrity of every package); CLI tree digest + browser tree digest stamped | `tools/hyperframes/0.9.52/` |
| Render browser | (part of install-renderer) the CLI's managed chrome-headless-shell 152.0.7977.30 | trust-on-first-use tree digest (upstream publishes none) | `tools/hyperframes/0.9.52/hf-cache/` |
| Rhubarb (optional) | `aether install-rhubarb [--from-zip FILE]` | archive + runtime SHA-256 | `tools/rhubarb/` |

A system FFmpeg, Chrome or Node is never replaced or removed. `AETHER_SYSTEM_FFMPEG=1` makes a process
use the system FFmpeg instead of the pinned one (recorded in provenance; doctor shows it as not pinned).

## Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Dev        # add -Rhubarb for phoneme lip sync
.\aether.ps1 doctor                                                 # strict; --dev / --quick / --json FILE
```

Prerequisites checked (not installed): Git for Windows (with `sh.exe`), Node.js 22+, Python 3.11, Google
Chrome. Every native command goes through `Invoke-Checked`: the installer stops at the first failure and
names the command and exit code. Tested from a folder whose path has spaces and non-ASCII characters
(`tests/test_installer.py`).

## Linux (Ubuntu 22.04 / 24.04, x86-64)

```bash
bash scripts/provision-linux.sh        # AETHER_RHUBARB=1 also provisions Rhubarb; PYTHON=python3.11 by default
.venv/bin/python -m aethercartoon doctor
```

Prerequisites: python3.11 (with `venv` and `lzma`), Node.js 22+, git, curl, Google Chrome or Chromium. No
`sudo` is needed (FFmpeg is project-local). The script runs with `set -euo pipefail`.

## Offline machines

Provision online once, then copy nothing else: production needs no network. To re-provision without
network: `aether install-renderer --offline` (npm cache + an existing chrome-headless-shell download),
`aether install-ffmpeg --from-archive FILE`, `aether install-rhubarb --from-zip FILE`.

## The optional HyperFrames source checkout

`install.ps1 -WithHyperFramesSource` clones the HyperFrames fork and builds it with bun (development only).
It is **not** the production renderer, is never built automatically, and its upstream tests are a separate
reference (see `docs/VERIFICATION.md`).

## Updating a pin

Change `aether.lock.json` (or regenerate `packaging/hyperframes/package-lock.json` from a reviewed
`npm install --package-lock-only`), run the installers, `scripts/license_inventory.py`, the unit suite and
the real E2E + offline jobs; record the evidence. Cache keys include every pin, so stale outputs are rebuilt.
