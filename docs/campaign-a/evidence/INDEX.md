# Campaign A evidence index

One row per gate: what was qualified, on which exact revision, which CI run, where the evidence is. Every merge to
`main` was approved by the owner. Raw logs live in CI artifacts and git-ignored `reports/`; these files are the
sanitized summaries. Status of the campaign: `docs/campaign-a/STATE.md`.

| Gate | Milestone | Tested revision | CI (exact SHA) | PR / merge | Evidence |
|---|---|---|---|---|---|
| G1 | A1 baseline, CI, input validation | `5f6ea34` (also `58b99ec`) | 46293837125; 46293274997 (4/4, E2E 0 skips) | #1 | [A1](A1-baseline-6175e18-20261129.md) |
| G2 | A2 content-addressed inputs, cache integrity | `c52b01d` | 46295370951 (unit 133 + E2E 2/2 both OS) | #2 | [A2](A2-cache-integrity-20261129.md) |
| G3 | A3 concurrency, transactional publication | `88a4895` | 46298543584 (unit 145 + E2E 3/3 both OS) | #3 | [A3](A3-concurrency-20261129.md) |
| G4 | A4 independent audiovisual acceptance | `94b85b0` | 46311776308 (unit 197 + E2E 4/4; negatives 32/32 both OS) | #4 | [A4](A4-av-acceptance-20261129.md) |
| G5 | A5 phoneme-aware lip sync | `83570a7` | 46391493709 + 46391501730 (unit 235 + E2E 5/5 both OS) | #5 | [A5](A5-lipsync-20261130.md) (+ JSON) |
| G6 | A6 reproducible provisioning, enforced offline (Linux) | `e90069b` | 46423091834 (6/6; offline enforced ubuntu) | #6 | [A6](A6-offline-provisioning-20261130.md) |
| G7 | A7 CPU performance, bounded resources | `ea1d123` | 46505872292 (6/6) | #7 | [A7](A7-cpu-performance-20261130.md), [PERFORMANCE.md](../../PERFORMANCE.md) |
| G8 | A8 long-form operations (owner-amended: 1- and 2-minute fixtures), sound effects | `1e73b7a` (PR head `abe3124`) | 46724190218; 46732823391 + 46732839948 | #8 (`c86acfa`) | [A8 long-form](A8-long-form-20261201.md), [A8 lip-sync](A8-lipsync-20261201.md) |
| G9 | A9 adversarial release qualification | `9b38e9b` (PR head `76e2644`) | fresh-provisioning 46827418622 (6/6, no caches); PR 46833879013 + push 46833830587 (6/6) | #9 (`d2df8e2`) | [A9](A9-release-qualification-20261202.md), [SECURITY.md](../../SECURITY.md) |
| A10 | candidate handoff (no gate of its own; G1-G9 must hold on the candidate) | see [A10](A10-release-handoff-20261202.md) | see A10 | pending owner | [A10](A10-release-handoff-20261202.md) |

Cross-cutting evidence: threat model and scans [SECURITY.md](../../SECURITY.md); licences [LICENSES.md](../../LICENSES.md)
and [THIRD_PARTY_NOTICES.md](../../../THIRD_PARTY_NOTICES.md); SBOM [sbom/](../../sbom/); formats
[SCHEMAS.md](../../SCHEMAS.md); differential oracle `tests/fixtures/reference/SUITE.json`; character-engine contract
[ACE-CONTRACT.md](../../ACE-CONTRACT.md).
