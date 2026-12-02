# Changelog

## v0.2.0 — 2026-12-02

Version bumped on the owner's decision (2026-12-02) after Campaign A (A1-A10 merged). Not tagged. Personal use only;
the application is not distributed.
Details: [docs/RELEASE-NOTES-v0.2.0.md](docs/RELEASE-NOTES-v0.2.0.md); evidence per milestone:
[docs/campaign-a/evidence/INDEX.md](docs/campaign-a/evidence/INDEX.md).

### Added
- CI on Windows and Linux: unit tests, real cold+warm end-to-end renders, offline jobs; skips in required jobs fail (A1, A6).
- Strict screenplay validation with error locations; asset references confined to allowed roots and copied by value (A1, A2).
- Content-addressed caches with digest-checked records, quarantine of damaged entries, `--force` (A2).
- Process-safe locks, transactional publication (`generations/`, `CURRENT.json`), kill/resume recovery (A3).
- Independent audiovisual acceptance (`verify`): frames, duration, timeline, dialogue (acoustic), audio mix, subtitles,
  sidecars, cues, mouth, motion, continuity, captions, sound effects; PASS / FAIL / UNVERIFIED / NOT_APPLICABLE (A4-A8).
- Phoneme-based lip sync with pinned Rhubarb Lip Sync, explicit backend choice and record (A5).
- Pinned project-local FFmpeg 9.1 and locked HyperFrames 0.9.52 runtime + browser; strict `doctor`; enforced offline
  production on Linux (network namespace) (A6).
- Bounded memory for verification and capture; worker sizing from free RAM; benchmark harness (A7).
- Per-action sound effects (`"sounds"`) with their own verification; batch production; long-form operations (A8).
- Limb-level motion measurement; targeted mutation testing; threat model and dependency scans (A9).
- Hash-pinned Python dependencies; portable manifests/reports; CycloneDX SBOM; versioned formats; frozen reference
  fixture suite (differential oracle); character-engine contract (A10).

### Changed
- Published `manifest.json` / `verify.json` no longer contain local absolute paths (A10).
- pytest 9.0.3 for tests (A10).

### Fixed (selection; full register in docs/campaign-a/STATE.md)
- Stale or corrupt cache entries could be reused; verification could be skipped before publication (A2, A3).
- Silent scenes cut a frame / shifted later scenes' audio (NEW-A4-03, NEW-A7-01).
- Lip-sync and motion oracle false results (NEW-A5-02/03/05, NEW-A7-03, NEW-A8-03, NEW-A8-05, NEW-A9-04).
- Relative output/cache roots broke compilation (NEW-A9-02).

### Known limits
See the release notes: films qualified up to about 1 minute; Windows offline production not enforced; one machine,
n=1 measurements; personal use only (owner decision: no distribution; licence questions closed).

## v0.1.0 — 2026-11-29

Initial local engine: screenplay -> Kokoro speech -> character-skill-build scenes -> HyperFrames render -> FFmpeg film.
