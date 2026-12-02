# A10 — Candidate handoff and release decision (2026-12-02)

Branch `campaign-a/a10-release-handoff` from main `d2df8e2` (A9 merge, owner-approved 2026-12-02; main CI on
`d2df8e2`: 6/6). Owner instructions for A10 (2026-12-02): also resolve the A9 owner items SEC-2 (hash-pinned Python
dependencies), SEC-3 (local paths in manifests), the pytest upgrade (SEC-5); ask the licence questions at the end.
Machine and rules as in A9 (Windows 11 dev machine, n=1, films of about 1 minute).

## 1. Code changes (each with a regression test)

| Item | Change | Reproducer / regression |
|---|---|---|
| SEC-3 | `util.portable` rewrites local paths when `manifest.json` / `verify.json` are written (generation-relative, `<project>/`, `~/`); in-memory reports unchanged | `test_written_verify_report_carries_no_local_paths` failed before (`C:\Users\...`); `test_portable_rewrites_local_paths_only`; E2E portability step now scans both whole files |
| SEC-2 | `requirements*.txt` hash-pinned (SHA-256 per installable file: cp311/py3 wheels for Windows x64 + manylinux x86-64, sdist) by `scripts/pin_hashes.py`; `install.ps1`, `provision-linux.sh`, CI use `--require-hashes`; unpinned pip self-upgrade removed; new `requirements-unit.txt` for the CI unit job | fresh venv: runtime + dev files install hash-checked, `pip check` clean, same set as the project venv (pytest version aside). **CI 5f404e4 unit jobs failed**: hash mode refused the unpinned transitive `typing-extensions` (soundfile); pinned in `3d51e7d`. That was a real gap: the old unit install pulled it unpinned |
| SEC-5 | pytest 8.4.2 -> 9.0.3; pinned dependencies | unit suite unchanged in result; pip-audit of all three files: no known vulnerabilities |
| tooling | `license_inventory.py` mis-parsed hash continuation lines | regenerated `docs/LICENSES.md`: only pytest 9.0.3 and its dependencies now classified dev/test |

## 2. Handoff deliverables

| Deliverable | Where |
|---|---|
| Release notes (platform support matrix, install, reproducible example commands, verified vs unverified outputs, migration from v0.1, rollback, known limits) | `docs/RELEASE-NOTES-v0.2.0.md` |
| Changelog | `CHANGELOG.md` |
| Versioned formats and compatibility rules | `docs/SCHEMAS.md` |
| Test evidence index (G1-G9: revision, CI run, PR, evidence) | `docs/campaign-a/evidence/INDEX.md` |
| SBOM (CycloneDX 1.5, deterministic, 159 components) + notices | `docs/sbom/aethercartoonstudio.cdx.json` (`scripts/sbom.py --check`; valid against the official CycloneDX 1.5 JSON schema with cyclonedx-python-lib 9.1.0 in the scanner venv), `THIRD_PARTY_NOTICES.md`, `docs/LICENSES.md` |
| Dependency contract for a future character engine (ACE) | `docs/ACE-CONTRACT.md` |
| Frozen reference fixture suite (differential oracle) | `tests/fixtures/reference/SUITE.json` (6 fixtures frozen from fully verified generations: hello, acceptance, silent, phonemes, a-day-out, longform-a8-1min), `scripts/reference_suite.py check`, `tests/test_reference_suite.py` (screenplay pins, agreement with the screenplays, 8 comparison counter-examples) |
| Security model | `docs/SECURITY.md` (SEC-2, SEC-3, SEC-5 resolved) |

Reference suite controls: a second qualified production of the 1-minute fixture (`e61cb28`) matches; the hello fixture
against the acceptance generation -> 5 differences; the spectral production of phonemes -> backend mismatch, two lines
60 ms later, `cues` FAIL (line placement depends on the cue backend: a backend mismatch is reported explicitly).

## 3. Runs on the A10 candidate

| Run | Revision | Result |
|---|---|---|
| Unit suite (Windows, local) | `0592f19` | 380 passed, 11 skipped (documented gates), 0 failed |
| 1-minute A8 fixture, offline, cold + warm (`bench.py`) | `0592f19` | cold exit 0 PASS 405.6 s (1.5 GB free RAM at start), warm exit 0 PASS 30.3 s; film `5bb045252049…` (identical to A8/A9); `reference_suite check` **MATCHES** |
| `produce hello --offline`, relative roots | `0592f19` | exit 0, published; **MATCHES** the reference; manifest/verify: no local path |
| `produce a-day-out --offline`, relative roots | `0592f19` | exit 0, published; **MATCHES** the reference; manifest/verify: no local path |
| CI push 46849193256 | `3d51e7d` (SEC-2/3/5 code; the later commits add the handoff set and the reference-suite tests) | 6/6 success: hash-checked installs on both OS, unit, real E2E both OS, offline enforced (ubuntu) + monitoring (windows) |
| CI fresh-provisioning dispatch 46854200574 (no caches; 0 cache restores) | `11c9c57` (code of this PR; later commits: evidence only) | **6/6 success**: unit 380/11 skips (windows), 375/16 (ubuntu), 0 failed; real E2E 8/8 both OS, 0 skips; offline enforced 1/1 (ubuntu), monitoring 1/1 (windows) |

## 4. Release recommendation

G1-G9 passed on their candidates, and G9 on `9b38e9b` with an independent review. A10 changed provisioning (hash
pins), the pytest version and how manifests are written; everything above was re-run on the A10 code. **Recommendation:
the candidate is ready for the owner's release decision as v0.2.0, for local single-user use under the documented
limits.** Not recommended without owner answers: any *bundled* distribution (installer, container, GUI) before the six
licence questions are decided. Remaining risks: SEC-1 (trusted-input model), SEC-4 (Windows offline not enforced),
SEC-6 (media parsers), n=1 / one machine, films of about 1 minute only, motion peak no longer separating frozen
negatives (the mean does), GSAP terms for any future authoring GUI.

Release steps on approval (not done): bump `0.1.0` -> `0.2.0` (`pyproject.toml`, `aethercartoon/__init__.py`; this
changes the compile cache key, so caches rebuild once), regenerate the SBOM, tag `v0.2.0` on the merge commit.

## 5. Owner decisions at the end of A10 (2026-12-02)

- Licence questions: **personal use only, no distribution**. Questions 1, 2, 4 and 5 (bundled distribution) are not
  applicable. Question 6 (rendered films) is accepted. Question 3 (GSAP): personal film production is not a product
  competing with Webflow's visual animation tools. Recorded in THIRD_PARTY_NOTICES.md; distributing would reopen them.
- Release decision (merge PR #10, bump 0.2.0, tag): pending.
