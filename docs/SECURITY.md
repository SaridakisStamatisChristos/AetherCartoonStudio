# Security and privacy model (A9 review, 2026-12-01)

AetherCartoonStudio is a **local, single-user** tool. This file records the trust boundaries, what the engine enforces,
what it does not, and the residual risks found in the A9 review. It is an engineering review, not a certification.

## Trust boundaries

| Input | Trust | Why |
|---|---|---|
| Screenplay JSON, character library, asset files (images, WAV sounds) | **Trusted local input**, like source code | The upstream compiler turns them into an HTML/JS composition that headless Chromium executes. Validation (types, sizes, ids, enumerated keys, asset confinement) protects against mistakes and keeps caches correct. It is **not** a sandbox for hostile screenplays. Do not render screenplays from untrusted sources, except under the Linux offline isolation (docs/OFFLINE.md), and even then only with a disposable workspace. |
| Pinned tools (HyperFrames runtime, chrome-headless-shell, FFmpeg, Rhubarb, Kokoro model, character-skill-build) | Trusted once their pins verify | Pins and digests: docs/PROVISIONING.md, `aether.lock.json`; `aether doctor` re-hashes them and never installs. |
| Generated outputs (generations/, manifests, verify reports) | Data | `aether verify` treats a generation folder as data. It never executes it outside the disposable probe copy, which runs in the pinned headless browser. |

## Review by threat (A9)

**Path escape.** Every asset reference is resolved against the screenplay's folder or a configured asset root
*after* symlinks and junctions are followed (`assets.resolve`, A2 / AC-12). It is confined to those roots, restricted
to an extension allow-list (images: png/jpg/jpeg/webp/gif/svg; sounds: wav), limited to 64 MB (sounds: 30 s, parsed
as WAV), and copied **by value** under a content-addressed, sanitised name into the build folder. The compiler reads
exactly the hashed bytes. Regressions: `tests/test_validation.py`, `tests/test_cache_integrity.py`, `tests/test_sfx.py`.
The output folder (`--out`) is chosen by the user and is not confined.

**Arbitrary asset execution.** The compositions use images only as `<img src>`, CSS `background-image: url()` and SVG
`<image href>`. In all three, browsers render SVG in *image mode*: scripts do not run and sub-resources are not fetched.
WAV sounds are decoded by FFmpeg and Chromium, so the media parsers are attack surface. Asset files are trusted
input (above). Every text file of a composition, `.svg` included, is scanned for network references before render
(`offline_audit`). With `--offline` a finding refuses the render.

**Secret leakage.** The engine uses no credentials, API keys or accounts. Child processes inherit the user's
environment (plus the offline and telemetry variables). Their output is bounded and kept in the generation's `logs/`.
Nothing is uploaded: the renderer runs with `HYPERFRAMES_NO_TELEMETRY=1` and `DO_NOT_TRACK=1`, and there is no
telemetry code in the engine.

**Data privacy.** `film.mp4`, `film.srt` and the scene evidence contain no local paths (checked in A9: container tags
are only encoder names). A9 found that `manifest.json` and `verify.json` recorded absolute local paths (the renderer
folder, the film path) incl. the OS user name; since A10 these files are written portable (paths inside the generation
relative, the project root as `<project>/...`, the home folder as `~/...`; E2E-checked). Logs under `logs/` may still
contain local paths of the producing machine: review them before sharing a generation folder.

**Network / offline.** Offline production is **enforced and certified on Linux x86-64 only** (network namespace,
loopback only; CI job `offline`). On Windows offline production is **unsupported for certification**: the CI job
only samples sockets (owner decision 2026-12-01; docs/OFFLINE.md). A9 / NEW-A9-01 repaired that monitor's attribution
(PID reuse).

**Supply chain.**

| Component | Pin |
|---|---|
| HyperFrames CLI 0.9.52 graph | `packaging/hyperframes/package-lock.json`, `npm ci` (sha512 integrity per package) |
| chrome-headless-shell | pinned version, trust-on-first-use digest of the runtime tree (stamp re-hashed by `doctor`) |
| FFmpeg 9.1 | archive SHA-256 per platform (`aether.lock.json`) |
| Rhubarb 1.14.0 | archive SHA-256 + runtime digest per platform |
| Kokoro model + voices | SHA-256 |
| character-skill-build, HyperFrames source fork | commit SHA (read-only) |
| GitHub Actions | full commit SHA |
| Python packages | exact versions + SHA-256 per installable file (Windows x64, Linux x86-64, sdist), `pip install --require-hashes` (A10; `scripts/pin_hashes.py`) |

## Scans (A9, re-run in A10; reproducible; raw output under reports/, not committed)

| Tool | Scope | Result |
|---|---|---|
| pip-audit 2.9.0 (`-r requirements.txt --no-deps --disable-pip`) | runtime pins | no known vulnerabilities |
| pip-audit 2.9.0 (`-r requirements-dev.txt ...`) | test-only pins | A9: 1 (pytest 8.4.2 PYSEC-2026-1845 / CVE-2025-71176). A10: pytest 9.0.3, `requirements.txt`, `requirements-dev.txt`, `requirements-unit.txt` (`--require-hashes`): **no known vulnerabilities** |
| npm 10.9.2 `audit --package-lock-only` | locked HyperFrames graph (126 packages) | 0 vulnerabilities |
| pip-licenses 5.0.0 (`--from=mixed`) + `scripts/license_inventory.py` | installed Python distributions; full graph | no change from docs/LICENSES.md; the GPL-3.0+ components (phonemizer, espeak-ng via espeakng-loader) and the six open owner licence questions remain open (THIRD_PARTY_NOTICES.md) |

Reproduce: create a separate tool venv (`py -3.11 -m venv tools/scan/venv`; `pip install pip-audit==2.9.0
pip-licenses==5.0.0`), then run the commands above; `npm audit` on a copy of `packaging/hyperframes/package*.json`.
pip-audit and npm audit query the public OSV / PyPI / npm advisory services with package names and versions.

## Residual risks

| Id | Risk | Priority |
|---|---|---|
| SEC-1 | Hostile screenplay / assets execute script in the headless browser (trusted-input model) | documented boundary |
| SEC-2 | Python dependencies installed by version without hashes | **resolved in A10** (hash-pinned, `--require-hashes`) |
| SEC-3 | Absolute local paths (user name) in manifest.json / verify.json | **resolved in A10** (written files are portable) |
| SEC-4 | Windows offline production not enforced (monitoring only) | P2, platform boundary (owner decision) |
| SEC-5 | Dev dependency pytest 8.4.2 advisory (multi-user UNIX tmp dirs) | **resolved in A10** (pytest 9.0.3) |
| SEC-6 | Media parsers (FFmpeg, Chromium) process user assets | documented (trusted input) |
