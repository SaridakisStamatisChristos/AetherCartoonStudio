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


## Campaign C activation — owner decision 2026-12-03

The owner explicitly accepted the integrated Campaign B baseline and instructed continuation. A10 acceptance remains bounded by its owner-approved scope. Current campaign: ACS-C-1.0, branch `campaign-c/c0-integration-baseline`. Earlier A/B-specific resumption instructions and prohibitions on C activation are historical; their invariants, evidence, and limitations remain in force. Read `docs/campaign-c/STATE.md` before action. The attached Campaign C specification v1.0 (archive SHA-256 `2fd057d2f55ac8bbc24672105d7c2322f6a4b403ded02843cd0c32573928ad30`) governs the full milestone order; C0 compatibility evidence must pass before C1. Owner acceptance is not evidence that previously unexecuted tests passed.

- C writes only to the new Studio campaign branch. ACE/character-skill-build, HyperFrames and original upstreams are read-only; no changes to existing pins or other branches. No merges, auto-merge, releases, tags, or Campaign D without new explicit authority; Campaign D is outside this campaign.
- Preserve INV-01 through INV-10, the original CLI and schemas, offline CPU production, and all actual A media verification requirements. Produce/replay/validate never call creative providers. No mandatory external model, GPU, payment, account or cloud renderer.
- Optional Gemini, OpenAI, Anthropic, configured local, manual and replay planning behind provider-neutral interfaces. Model proposals are untrusted data, not authority or executable content; no arbitrary commands, paths, URLs, code, SVG execution or installs. Versioned schemas and actual pinned registries constrain assets, voices, timings and actions. Fail closed on unknown/unsafe input; no silent substitution.
- Immutable-by-hash, revisioned artifacts, causal stage dependencies, exact approval digests, durable event/usage ledger, rollback and targeted invalidation. Do not silently mutate released episodes. Enforce persisted request/token/time/cost budgets, explicit external and potentially billable opt-in, bounded retries, no ambiguous-call blind resend, no quota evasion, no credentials or private inputs in Git/logs/browser storage.
- Local editor loopback by default; origin/CSRF checks for writes, bounded request bodies, confined paths, escaped content, no default external asset fetch. Preserve license/provenance and original artwork; personal-use-only distribution posture remains. No commercial readiness claim.
- Separate technical verification from editorial judgment. Preserve failed artifacts, exact revision and tool versions, fixture and media digests, counts/skips, independent negative controls and unresolved limitations. Mock transport only for narrow tests; no mocked acceptance films, no external calls in routine CI. Real CPU smoke and supported-platform tests must execute; long-film/editorial and opted-in live-provider gates remain separately qualified. Roles are working disciplines, not independent processes.
- Milestones C0 through C14 in order as gates permit; no speculative implementation beyond failed or unverified prerequisites. Update `docs/campaign-c/STATE.md`, evidence and decisions; maintain exact HEAD and pending-operation recovery, bounded context and retry discipline. Prepare draft PRs only; green CI is not authorization to merge.


## Owner C0 verification scope amendment — 2026-12-03

The owner explicitly requests one or two new videos maximum because many prior films exist and the production runtime has not changed. For the C0-only documentation and qualification diff against accepted main `95a5dffe157edd4888dd2105f3fd1df8b06e5452`, use one frozen `acceptance` film (two scenes, overlapping dialogue, silence and fade) rendered once per old/current ACE pin on Linux: two new films total. Reuse main run `47179897912` (seven successful jobs) and prior qualified media, with both-platform unit tests and exact changed-path/lock-blob guard. All other fresh paired fixtures and Windows paired renders are deferred by owner scope, not passed. The full existing CI matrix remains default for any runtime, dependency, unknown-path, different-base or non-PR change and final qualification. No production verifier or acceptance thresholds changed. Existing C0 exact paired evidence and capability review still required within the amended scope. C1–C14 remain gated on C0. This supersedes the earlier 24-render C0 plan only; C12/C13 final requirements remain unchanged.

## Owner C5 contrast acceptance — 2026-12-04

The current owner explicitly accepted the reported 4.99 instead of 5.0 result for
the preserved C5 height-350 film, SHA-256
`9cc7fd8e6d20e056dad89d00db503855ad4a3708be23f3701d6f0eac0eea6d00`.
This is a grayscale contrast measurement, not a timing error. C5 may close as
USER_ACCEPTED_DEVIATION and C6 may proceed after its other requirements are checked.
The exact approval scope and five artifact digests are recorded in
`docs/campaign-c/evidence/C5-owner-acceptance-20261204.json`. This supersedes earlier
C5-blocked continuation instructions for this one observation. Preserve the technical
FAIL, original failed media and verifier threshold 5.0. No automatic exception for
other films, no verified-film publication, no independent editorial approval and no
merge/release/tag/Campaign D authority is implied.
