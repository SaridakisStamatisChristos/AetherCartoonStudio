# Campaign A checkpoint

```yaml
campaign: ACS-A-1.0
lifecycle: ACTIVE
branch: campaign-a/a2-cache-integrity   # stacked on campaign-a/a1-ci-baseline (PR #1)
head: c52b01da4ee7b370c6d097fac739346c2cf8c55f   # A2 tested candidate (CI 46295370951 green)
parent: 5f6ea34461df4014cc6c3ec1a9c134f2315bd86a   # A1 candidate, CI run 46293837125 green
baseline: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
last_accepted_milestone: none   # A1 gate passed; acceptance = owner merge of PR
active_milestone: A2
requirements: [INV-01, INV-02, INV-03, INV-04, INV-05, INV-06, INV-07, INV-08, INV-09, INV-10]
gates:
  G1:
    status: PASS                # CI run 46293274997 on 58b99ec: 4/4 jobs success, e2e 0 skips on both OS
    tested_revision: 5f6ea34 (CI 46293837125; 58b99ec also green, CI 46293274997)
    environment: local Windows 11 / Py 3.11.9 / Node 22.17.0 / FFmpeg 9.1; CI windows-2022 + ubuntu-24.04
    evidence: docs/campaign-a/evidence/A1-baseline-6175e18-20261129.md
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/1
    limitation: A1 is the foundation only. Upstream HyperFrames source tests are not part of CI (known Windows failures, see VERIFICATION.md)
findings:
  AC-01: {state: repaired+verified (CI 46293274997), evidence: A1 evidence (static: no workflows at anchor), fix: .github/workflows/ci.yml}
  AC-12: {state: reproduced+repaired, regression: tests/test_validation.py, evidence: evidence/A1-repro-ac12.py}
  AC-19: {state: reproduced+repaired, regression: tests/test_integration.py (isolated roots, invocation asserts)}
  G2:
    status: PASS                # CI 46295370951 on c52b01d: unit 133 + real E2E 2/2 (0 skips) on windows-2022 and ubuntu-24.04; INV-05 a-day-out re-render 9/9
    tested_revision: c52b01d
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/2 (base campaign-a/a1-ci-baseline)
    evidence: docs/campaign-a/evidence/A2-cache-integrity-20261129.md
  AC-02: {state: reproduced+repaired, regression: tests/test_cache_integrity.py, tests/test_integration.py::test_selective_rebuild_corruption_recovery_and_force}
  AC-04: {state: reproduced(static)+repaired, regression: test_fingerprint_tracks_relevant_content_not_head_only, test_strict_policy_*}
  AC-05: {state: reproduced+repaired, regression: test_truncated_media_*, test_cache_hit_requires_matching_digest_*, test_tampered_or_truncated_wav_*}
  AC-06: {state: reproduced+repaired, regression: test_force_bypasses_speech_cache, E2E force step}
  AC-11: {state: partially repaired (TTS + tool identities in keys; strict pin policy); remaining: npm transitive lock for HyperFrames -> A6}
  AC-12: {state: path confinement added in A2 (assets.resolve)}
  AC-03: {state: static, note: "shared build/ reused across isolated-cache run (observed A1); owner A3"}
  NEW-A2-01: {state: reproduced+repaired, note: "renderer writes work files into composition folder; render now uses disposable copy"}
  AC-07/08/09/10/13/14/15/16/17/18/20: {state: static, owner: per CAMPAIGN-A table}
operations: []
next_action: A3 (concurrency, transactional publication, recovery) on branch campaign-a/a3-concurrency stacked on A2: per-key process locks, unique job workspaces (build dir per job), generation-directory publication with committed pointer, relative manifest paths (AC-17), stale sidecar removal (AC-18), subprocess timeouts + process-tree cleanup, fault matrix tests
blockers: []
rollback: "main is untouched (6175e18). Drop branch campaign-a/a1-ci-baseline to roll back; no user files or forks modified."
```

## Notes for resuming

- Forks are read-only. character-skill-build `59e01db2` and hyperframes `da8c087c` were both clean at the start of A1.
- The local full-install E2E command is `AETHER_REQUIRE_E2E=1 .venv/Scripts/python.exe -m pytest tests/test_integration.py`, about 50 s.
- Merging and releasing require owner approval. Campaign B is not authorized.
