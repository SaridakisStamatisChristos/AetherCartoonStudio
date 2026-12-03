# AGENTS.md — Shared engineering contract

Applies to all coding agents and humans working in AetherCartoonStudio. `CLAUDE.md` adds Claude Code workflow details; `docs/CAMPAIGN-A.md` is the current implementation plan. If existing instructions are present, reconcile them without silently deleting legitimate prior requirements. Current user authority takes precedence.

## Repository boundary

Campaign A is confined to AetherCartoonStudio. Both external forks remain read-only, pinned dependencies. No upstream commits, resets, pushes, English translation, character redesign, licensing changes, GUI or AI director in this campaign. No changes to unrelated repositories. Preserve baseline evidence and original copyright notices. Feature branches and PRs only; merge/release requires explicit approval.

## Invariants

| ID | Contract |
|---|---|
| INV-01 | A valid scripted film can be rendered locally on CPU without paid service, credentials, LLM or network after provisioning. Distinguish observed offline from enforced isolation. |
| INV-02 | A cache hit must correspond to the same effective inputs and validated artifact; partial/corrupt/stale entries cannot be published as valid. |
| INV-03 | Concurrent jobs cannot corrupt each other's work or publish mixed generations; same-output collisions are serialized or rejected explicitly. |
| INV-04 | Every output has a manifest identifying input, dependency and artifact provenance. Failed verification cannot be published as a verified film. |
| INV-05 | Existing valid v0.1 example films and screenplay semantics remain supported, unless a documented correctness change explicitly requires migration. |
| INV-06 | Character identities, speech assignments and authored timeline survive scene boundaries; intentional wardrobe changes are allowed and distinguished from identity drift. |
| INV-07 | Verification checks match what they claim to measure, reject representative counterexamples and distinguish PASS/FAIL/UNVERIFIED/NOT_APPLICABLE. |
| INV-08 | CI and benchmarks report actual executions, revisions, environment, skips and failures. No gate may pass by omission or placeholder. |
| INV-09 | User-owned files and existing dependency worktrees are not destroyed or silently modified. |
| INV-10 | No secret, personal path or private raw logs in tracked evidence; licenses and third-party provenance remain intact. |

## Implementation conventions

- Python 3.11 baseline; explicit types and errors at boundaries; prefer small typed modules over one giant pipeline. Use pathlib, explicit UTF-8, structured subprocess arguments, safe path confinement and clear errors. No shell interpolation of screenplay data. Platform-specific behavior must be covered or explicitly unsupported.
- Distinguish source screenplay paths, asset roots, immutable cache, per-run scratch and published outputs. Use unique temporary names, process-safe locking with bounded waits, validate before atomic publication. Document local-filesystem guarantees and unsupported network-filesystem semantics.
- Strict JSON types, finite values, schema versions and explicit error locations. No silent coercions or undocumented fallbacks. Preserve backwards compatibility for valid legacy inputs.
- Use exact rational/integer frame or sample positions where timing warrants it; specify conversion/rounding at boundaries. Avoid accumulating float drift; tolerate only documented codec/container granularity.
- Dependency inputs must include actually executed versions and relevant content hashes. Mutable working trees cannot masquerade as pinned source. Keep dependency licenses separate from project license.
- Tests are independent of real user's files; use temporary roots, synthetic data and fixture dependencies. Real end-to-end gates must render with actual Kokoro, character engine, HyperFrames and FFmpeg; mocks may only test narrow behavior.
- Avoid secrets/network for default unit tests; do not run untrusted screenplay content outside a documented trust boundary. Do not claim that a local-input tool is a hardened untrusted-code sandbox.

## Verification workflow

1. Identify exact contract, smallest counterexample and ownership boundary. Reproduce before patching where possible.
2. Implement; then run positive, negative, boundary and recovery tests. Reject deliberately corrupted inputs, not merely assert nominal output exists.
3. Review using independent expectations and inspect actual rendered artifacts. CI should exercise supported platforms, exact candidate commit and required non-skipped jobs; platform blockers remain visible.
4. Preserve old reports; add new evidence with SHA, test command, exit, count, skips, versions, workload, hashes and limits. Never transfer evidence across incompatible revisions or environments without revalidation.
5. Record a small checkpoint in `docs/campaign-a/STATE.md`: campaign ID, lifecycle, branch, HEAD/parent, last accepted milestone, active findings, gate statuses/evidence paths, next action, pending operations, blockers and rollback strategy. If branch diverges, reconcile before continuing.

## PR and completion policy

Use one coherent PR per milestone (or explicitly justified combined milestone). Include issue IDs, contract changes, reproducers, test outcomes, CI links, remaining risks and rollback. No auto-merge unless current user explicitly authorizes it. Do not start Campaign B merely because Campaign A looks good; Campaign A exit requires the full specification and user release decision.

## Campaign B adoption — owner request 2026-12-03

The owner explicitly requested completion of the existing character-engine Campaign B and integration into this
repository, including necessary pin changes. That request authorizes in-scope character-engine repairs and Studio
adoption work on feature branches; the earlier Campaign A read-only dependency boundary is historical to Campaign A.
Preserve the installed baseline dependency and existing worktrees; use an isolated candidate checkout. HyperFrames
and original upstream remain read-only. All integrity, concurrency, provenance and verification invariants above
continue to apply. No Campaign C, new merge/release, rename or license change is implied. Resume from
`docs/campaign-b/STATE.md`; distinguish the supplied reference documents from the current owner's action authority.
