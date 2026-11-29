# Campaign A checkpoint

```yaml
campaign: ACS-A-1.0
lifecycle: ACTIVE
branch: main   # A1-A3 merged (owner-approved 2026-11-29); A4 branches from main
head: 51703187ee3484fa3269c7ee00ea305870cef285   # merge of #3; tree identical to tested A3 branch; CI 46299832451 green on main (4/4, real E2E both OS)
parent: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb   # v0.1 audit anchor (previous main)
baseline: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
last_accepted_milestone: A3   # PRs #1, #2, #3 merged into main by owner approval (merge commits; tested SHAs 5f6ea34, c52b01d, 88a4895 are ancestors of main)
active_milestone: A4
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
  G3:
    status: PASS                # CI 46298543584 on 88a4895: unit 145 + real E2E 3/3 (0 skips) on windows-2022 and ubuntu-24.04
    tested_revision: 88a4895
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/3 (base campaign-a/a2-cache-integrity)
    evidence: docs/campaign-a/evidence/A3-concurrency-20261129.md
  AC-03: {state: reproduced+repaired, regression: tests/test_concurrency.py, E2E concurrency step}
  AC-14: {state: partially repaired (bounded subprocess output); verifier full-PCM decode remains -> A7}
  AC-17: {state: reproduced+repaired, regression: E2E portability step}
  AC-18: {state: reproduced+repaired, regression: E2E sidecars step + verify 'sidecars' check}
  INV-04-publish-before-verify: {state: reproduced+repaired, regression: E2E failed-verification step, test_publication_pointer_*}
  NEW-A2-01: {state: reproduced+repaired, note: "renderer writes work files into composition folder; render now uses disposable copy"}
  AC-07/08/09/10/13/15/16/20: {state: static, owner: per CAMPAIGN-A table}
  # Resume protocol: read CLAUDE.md, AGENTS.md, docs/CAMPAIGN-A.md and this file; reconcile git/CI; start at next_action. Do not repeat A1-A3.
operations: []
next_action: A4 (independent audiovisual acceptance: AC-07/08/09/13/16) on new branch campaign-a/a4-av-acceptance from main (51703187). Start: reproduce AC-08 (unrelated audio passes RMS check), AC-13 (SRT end times unchecked), AC-16 (duration derived from rendered parts), AC-09 (silent film fails), AC-07 (cues pass without rendered mouth).
blockers: []
rollback: "v0.1 is 6175e18. A1-A3 are merge commits on main; revert merge commits individually (#3, then #2, then #1) if needed. No user files or forks modified."
```

## Notes for resuming

- Forks are read-only. character-skill-build `59e01db2` and hyperframes `da8c087c` were both clean at the start of A1.
- The local full-install E2E command is `AETHER_REQUIRE_E2E=1 .venv/Scripts/python.exe -m pytest tests/test_integration.py`, about 50 s.
- Merging and releasing require owner approval. Campaign B is not authorized.
