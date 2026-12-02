# AetherCartoonStudio v0.2.0 — release candidate notes

**Status: candidate, not released.** Campaign A qualified this candidate (gates G1-G9, evidence index
[campaign-a/evidence/INDEX.md](campaign-a/evidence/INDEX.md)). Tagging, the version bump (`0.1.0` -> `0.2.0` in
`pyproject.toml` and `aethercartoon/__init__.py`) and any distribution need the owner's decision. Licence questions: closed by the owner (2026-12-02): personal use only, no distribution
([THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)); distributing would reopen them.

## What it is

A local, CPU-only, offline-capable screenplay-to-cartoon engine: JSON screenplay -> Kokoro speech -> character
compiler (character-skill-build, external pinned checkout) -> HyperFrames render -> FFmpeg film. It verifies every
film independently before publishing it. No account, API key, LLM or cloud service is needed.

## Platform support

| Platform | Production | Offline production | Status |
|---|---|---|---|
| Windows 10/11 x64 | supported (CI: windows-2022; dev machine Windows 11) | runs with `--offline`; **not enforced, not certified** (CI samples sockets only; owner decision) | supported |
| Linux x86-64 | supported (CI: ubuntu-24.04) | **enforced** (network namespace, loopback only) and certified in CI | supported |
| macOS, ARM | — | — | unsupported (no pinned tools) |

Requirements: Python 3.11, Node.js 22+, Git; Google Chrome or Chromium (scene timing by the compiler); about 1.2 GB disk
for the provisioned tools, models and venv (measured on the Windows dev machine; caches and outputs come on top); RAM: the engine sizes capture workers from free memory (docs/PERFORMANCE.md).

## Install (online once, then offline)

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Dev     # Windows; Linux: bash scripts/provision-linux.sh
.\aether.ps1 install-renderer                                    # locked HyperFrames 0.9.52 + pinned browser
.\aether.ps1 install-ffmpeg                                      # pinned FFmpeg 9.1 (project-local)
.\aether.ps1 install-rhubarb                                     # optional: phoneme-based lip sync
.\aether.ps1 doctor                                              # strict check against aether.lock.json; never installs
```

Python packages install with `--require-hashes` from hash-pinned files (`scripts/pin_hashes.py`). Details:
[PROVISIONING.md](PROVISIONING.md), [OFFLINE.md](OFFLINE.md).

## Reproducible example commands

```powershell
.\aether.ps1 produce examples\films\hello.screenplay.json --offline          # 9 s, 1 scene
.\aether.ps1 produce examples\films\a-day-out.screenplay.json --offline      # 69.8 s, 2 scenes, 13 lines
.\aether.ps1 produce examples\bench\longform-a8-1min.screenplay.json --offline   # 66.1 s, 3 scenes, sound effects
.\aether.ps1 verify outputs\a-day-out                                         # re-run the acceptance checks
.\.venv\Scripts\python.exe scripts\reference_suite.py check a-day-out outputs\a-day-out\generations\<id>
.\.venv\Scripts\python.exe -m pytest -q                                       # unit tests
```

Exit codes: `produce` 0 = verified and published; non-zero = not published (failed/unverified generations are kept
under `failed/` or `unverified/`). `verify` 0 = PASS, 2 = not PASS.

## Verified versus unverified outputs

Only a film whose verification is **PASS** is published (`generations/<id>/`, pointed to by `CURRENT.json`). FAIL goes
to `failed/`, UNVERIFIED and `--no-verify` to `unverified/`; neither replaces the published film. A production with
unpinned or modified tools runs in dev mode and its manifest says `"release_qualified": false`. Each generation carries
`manifest.json` (inputs, dependency identities, cache keys) and `verify.json` (every check's measurements); since A10
both are portable (no local paths).

## Migration from v0.1

- Screenplays: every valid v0.1 screenplay stays valid (format v0.1, additive changes only). Newly rejected because
  they cannot be verified: `music`, per-turn `audio`, per-turn `voice`.
- Outputs: v0.1-A3 generations verify as UNVERIFIED (no evidence to check them), never PASS; re-produce them.
- Caches: stage versions changed since v0.1, so old cache entries are not reused (they are rebuilt, never trusted).
- Tools: FFmpeg is now the pinned project-local 9.1 (`aether install-ffmpeg`); the renderer is the locked runtime
  (`aether install-renderer`), never `npx`. Run `doctor` after updating.
- Formats and their versions: [SCHEMAS.md](SCHEMAS.md).

## Rollback

`main` history: v0.1 is `6175e18`; each milestone is one merge commit (A1-A9: PRs #1-#9; A10: its PR). Revert merge
commits newest first (`git revert -m 1 <merge>`). Caches are content-addressed and versioned per stage, so going back
does not reuse incompatible entries. Published generations stay valid files; an older engine may report them
UNVERIFIED.

## Known limits (no claims beyond these)

- Qualified on films up to about 1 minute (66-70 s fixtures); no claim for longer films (owner decision, A8).
- One development machine; every performance and quality measurement is n=1.
- Verification thresholds are calibrated on labelled fixtures (not blind), not perceptual guarantees; caption
  legibility is not measured; Windows offline production is not enforced.
- Screenplays and assets are trusted local input ([SECURITY.md](SECURITY.md)); `logs/` may contain local paths.
- English speech only (`en-us`, `en-gb`); characters limited to the rigs of the pinned character-skill-build.
- Personal use only (owner decision): not qualified or licensed for distribution; see THIRD_PARTY_NOTICES.md.

## Dependencies

Pins: [aether.lock.json](../aether.lock.json), `requirements*.txt`, `packaging/hyperframes/package-lock.json`.
SBOM (CycloneDX 1.5, 159 components): [sbom/aethercartoonstudio.cdx.json](sbom/aethercartoonstudio.cdx.json)
(`scripts/sbom.py --check`). Licences: [LICENSES.md](LICENSES.md), [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
