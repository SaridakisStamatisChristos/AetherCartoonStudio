# Campaign A checkpoint

```yaml
campaign: ACS-A-1.0
lifecycle: ACTIVE
branch: campaign-a/a1-ci-baseline
head: 58b99ec929164835f57302784054fff464219a14   # tested code SHA (docs-only commits may follow)
parent: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
baseline: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
last_accepted_milestone: none   # A1 gate passed; acceptance = owner merge of PR
active_milestone: A1
requirements: [INV-01, INV-02, INV-03, INV-04, INV-05, INV-06, INV-07, INV-08, INV-09, INV-10]
gates:
  G1:
    status: PASS                # CI run 46293274997 on 58b99ec: 4/4 jobs success, e2e 0 skips on both OS
    tested_revision: 58b99ec
    environment: local Windows 11 / Py 3.11.9 / Node 22.17.0 / FFmpeg 9.1; CI windows-2022 + ubuntu-24.04
    evidence: docs/campaign-a/evidence/A1-baseline-6175e18-20261129.md
    limitation: A1 is the foundation only. Upstream HyperFrames source tests are not part of CI (known Windows failures, see VERIFICATION.md)
findings:
  AC-01: {state: repaired+verified (CI 46293274997), evidence: A1 evidence (static: no workflows at anchor), fix: .github/workflows/ci.yml}
  AC-12: {state: reproduced+repaired, regression: tests/test_validation.py, evidence: evidence/A1-repro-ac12.py}
  AC-19: {state: reproduced+repaired, regression: tests/test_integration.py (isolated roots, invocation asserts)}
  AC-03: {state: static, note: "shared build/ reused across isolated-cache run (observed A1); owner A3"}
  AC-02/04/05/06/07/08/09/10/11/13/14/15/16/17/18/20: {state: static, owner: per CAMPAIGN-A table}
operations: []
next_action: A1 PR open for owner review; A2 branch campaign-a/a2-cache-integrity stacked on A1 (content-addressed assets, cache integrity, provenance)
blockers: []
rollback: "main is untouched (6175e18). Drop branch campaign-a/a1-ci-baseline to roll back; no user files or forks modified."
```

## Notes for resuming

- Forks are read-only. character-skill-build `59e01db2` and hyperframes `da8c087c` were both clean at the start of A1.
- The local full-install E2E command is `AETHER_REQUIRE_E2E=1 .venv/Scripts/python.exe -m pytest tests/test_integration.py`, about 50 s.
- Merging and releasing require owner approval. Campaign B is not authorized.
