# Current C6 preview correction — 2026-12-04

ACS-C-1.0; lifecycle **C6_TECHNICAL_LOCAL_PASS_PENDING_CI_EDITORIAL**.
Branch campaign-c/c0-integration-baseline, draft PR #15. Latest candidate parent
is d4f8d6c2f722ab414472deef6e000bcd9f758ae1; resolve subsequent HEAD from Git.

Owner noticed that the qualification film repeated “Hello, Fern” twice. It was
authored in both scenes, not duplicate playback. The second greeting is now removed.
The first native scene render was reused; only the affected second scene rendered
again. Corrected film: 15.541667 s, exactly two distinct spoken lines, greeting once.
MP4 SHA-256: 870236a548f17bc156c85ede7fe58391f2228cbca7ee9d9bab043c6d963e2ba3.
Generation: build/campaign-c/c6-flat-dialogue-corrected/film/generations/
20261204-165822-566916-4f046b. All applicable A gates and 12 decoded-pixel,
12 shifted-control and 12 visibility checks PASS. Old films/reports are preserved.

Production code/pins are byte-identical to d4f8d6c. Six unchanged fixture documents
were rederived and hash-matched; the changed group fixture passed fresh native
compile/geometry/raster/negative checks. Current corpus totals: seven fixtures,
425 subject samples, 16 native raster checks, 56 rejected geometry/time controls,
three direction warnings. Evidence: evidence/C6-owner-dialogue-correction-20261204.json.
Earlier C6-flat-camera-visibility.json remains historical; its 494-sample workload
and repeated-greeting film are not silently relabeled as the corrected workload.
One additional film/one new native renderer call occurred for this owner feedback;
cumulative flat work is three films/five native scene renderer calls, including the
preserved UNVERIFIED harness run. This correction was editorial, not score seeking.

At parent d4f8d6c: hosted units Windows 764 pass/12 skips and Linux 757 pass/19 skips;
offline Linux isolation and Windows monitoring jobs, C0 pair 47357748288, voice
47357748258 and catalog 47357748300 succeeded. Ordinary 47357748211 cold/warm jobs
were still running at this checkpoint, not passed. Synthetic merge
4e121701327472376d7b934a67f0a38f27046b6f has the identical full tree to d4f8d6c.
New candidate CI must be checked after push; do not transfer parent status.

Pending operation: commit/push this fixture/evidence revision, inspect its exact CI,
and record a human editorial disposition for the corrected film. Owner feedback
on the earlier film is not acceptance of this revision. C6 closure/C7 remain gated.
No runtime or verifier change, no thresholds/pins/dependency edits, providers/spend,
merge/release/tag or Campaign D. Rollback reverts only this Studio fixture revision;
retain all original media, reports and validated cache objects.

## Prior C6 technical checkpoint — preserved

# Campaign C — current continuation checkpoint (2026-12-04)

Campaign ACS-C-1.0; lifecycle **C6_TECHNICAL_LOCAL_PASS_PENDING_CI_EDITORIAL**.
Branch campaign-c/c0-integration-baseline; draft PR #15. Implementation parent
7d420b99abc6fa8991bef6c0d98beb68aef9f535; resolve the subsequent candidate HEAD
from Git. C5 exact owner deviation is preserved. C7–C14 remain unstarted/gated.

Requested Foundry flat-camera bridge and remaining technical visibility checks
are implemented in Studio only. Native SDK restores data-only turn hints/options
after the unchanged pin's parser; actor/turn mapping, speech timing and timeline
extent are checked before cache publication. Both adapter sources/configuration
are keyed. Unsupported expansion/parallel/partner layouts fail closed; no camera
transform or tracking callback is invented. Native cuts measure 1 ms.

Seven frozen real-pin flat fixtures pass: close with captions, group/pet, moving
speaker, offscreen reaction, detached narrator over set, vertical short and two-shot
dialogue. 494 intermediate/boundary subject samples and 16 native raster checks;
56 actual-trace corruptions rejected, three screen-order reversals warned.
Four opaque-cover controls reject required visibility while preserving explicit
full occlusion. World geometry rechecked 195+183 PASS without another world film.
Raster contribution is bounded native flat evidence, not semantic recognition or
world occlusion qualification. Portrait/etc. do not each have encoded film evidence.

Final two-scene 1080p flat film (21.3 seconds) passes all applicable A gates and
12 decoded subject patches/12 shifted controls/12 visibility checks. Minimum visible
fraction 0.99992. MP4 SHA-256:
0b8c32ac256ecab6b7d5fab894d936d46a7022f46f0d242053ada757da132efc.
Preserved generation: build/campaign-c/c6-flat-qualified/film/generations/
20261204-163618-547208-1e2a2a. Local verified publication only; no release.
An earlier equal-digest flat film remains UNVERIFIED because the harness omitted
its screenplay source path. Two new flat films/four native scene renderer calls
occurred, not one. Earlier pre-render fixture failures and the UNVERIFIED report
are preserved. No A threshold change or inherited C5 waiver.

Evidence: evidence/C6-flat-camera-visibility.json; contract: C6-SHOTS.md.
Local broad suite 764 passed/11 skipped/zero failed, 191.22 s. Collected before
one additional real SDK E2E test, which separately passed in 39.16 s with actual
Kokoro/pin/browser and no film; it now runs in both platform E2E jobs. Focused 51
passed. Wheel new-module/JS bytes match source, built with the existing isolated
packager; initial main-venv attempt lacked bdist_wheel (not a product failure).

Exact preceding 7d420b9 workflows observed completed/success: ordinary 47343848441,
C0 47343848467, voice 47343848487, catalog 47343848472. These are historical only.
Current candidate requires its own full ordinary matrix plus C0/voice/catalog;
the new SDK test adds one real compile/probe E2E case. Pending operation at this
checkpoint: commit/push and inspect
exact-candidate CI. Do not copy earlier green status. Raw receipt at
build/campaign-c/c6-candidate-ci.json, when written, must match the candidate SHA.

First remaining closure gate: human composition/pacing editorial disposition plus
exact-candidate hosted qualification. Same-assistant contact inspection is not
independent editorial approval. Technical request is implemented; do not mark full
C6 complete or begin C7 from numerical checks alone. No provider calls/spend,
dependency/pin edits, other-branch writes, merge/release/tag or Campaign D.
Rollback: revert only Studio feature-branch changes, retaining original failed/
unverified media and validated immutable caches; never reset dependency/user trees.

## Previous checkpoint — preserved historical evidence

# Campaign C — current continuation checkpoint (2026-12-04)

Campaign ACS-C-1.0; lifecycle **C6_IN_PROGRESS**. C5 accepted with exact owner
contrast deviation (receipt evidence/C5-owner-acceptance-20261204.json). That
exception is not a waiver for new C6 films. C7–C14 not started. Branch
campaign-c/c0-integration-baseline, draft PR #15. Current repair parent
2542f05653cf0cac682b2ed91fc1a3dd6cd8d1f8; resolve later HEAD from Git.

Exact 367b7ba CI now completed/success: ordinary 47310592049 all seven jobs; C0 pair
47310592039, voice 47310592273, native catalog 47310592029. No transfer to new edits.

C6 now includes deterministic versioned world shot grammar, separate exact fallback
permissions and warning acknowledgements, compiled-input binding, intermediate
native bounds checks, decoded-pixel/reference checks and local timeline/contact
HTML. CLI: project shots plan/check/preview. C6-SHOTS.md describes exact contracts
and limits. Unsupported flat close/reaction/insert/over-shoulder framing is explicit;
no invented camera behavior or silent fallback. Source ZIP/specification unchanged.

Local working candidate: 108 focused tests passed; broad Windows suite 735 passed,
11 skipped, zero failed, 138.05s. Actual native preflight passed 378 required-subject
samples across two scenes at a native 1920x1080 canvas. Four existing Kokoro voice
clips reused. A qualification-script cache-identity ambiguity was corrected by
recording real compiler outputs; its failed preflight rendered zero films.

The one C6 film completed (255 seconds): original motion FAIL for Fern, all other
applicable A gates PASS. Preserved original generation and report. Causal A9
appendage repair now measures visible native tails at the existing body camera
scale, without lowering any threshold. Synthetic pre-repair failure reproduced;
real frozen-pan and tail-only-suppressed controls rejected, humans still pass.
Same encoded film rechecked PASS on all applicable A gates, with original FAIL
report unchanged. C6 frame-zero reference initialization and cache-stamp identity
repairs pass 378 geometry samples/39 pixel patches/39 rejected shifted controls.
Native loader provenance now independently rebuilt before browser probing.
Portrait preflight: 180 geometry samples PASS; no portrait film/pixel qualification.
Final local suite: 738 passed, 11 skipped, zero failed, 120.43s; focused 109 passed.
Evidence: evidence/C6-world-media-qualification.json (actual source/artifact hashes).
No local process pending. At exact 2542f05 a new A-verified local generation
reused both scene renders and assembled film (zero new renderer calls), 19 seconds.
Identical MP4 hash; original FAIL report preserved. Receipt:
evidence/C6-cache-replay-2542f05.json. Contact sheets and verified MP4 remain in
ignored build/campaign-c/c6-native-qualification/film/generations/20261204-150835-505220-b52a17.

Hosted catalog failure at 2542f05: eager C6 CLI registration imported NumPy into
lightweight catalog commands. Real -S repro: two failures before lazy import repair;
46 focused tests pass after. Actual pin catalog export also passes with -S, no
site-packages. No CI/dependency changes. Latest broad pre-import-fix test evidence
is 738/11 skips; new two tests add focused coverage. New exact-head CI pending;
older 2542f05 ordinary/C0 jobs were queued, voice passed, catalog failed. Do not
claim all-green until new candidate workflows are inspected.

Latest C6 addition: data-only flat intent adapter and native camera-timeline traces.
Complete source/library digest checks and full sequential-turn coverage; no story
field changed and no render permission implied. Literal native shot:false now
admitted; true/numbers/null remain rejected. Legacy real-pin preflight compiled
with two cached voice clips and observed face/wide camera moves. Foundry preflight
correctly revealed its native turn admission excludes shot, despite browser SDK
functions. The adapter fails closed with FOUNDRY_TURN_CAMERA_BRIDGE_REQUIRED; no
Foundry camera draft is emitted. Need a Studio SDK bridge, not a dependency edit.
No new film for flat work. Full local tests now 750 passed/11 skipped/zero failed,
128.92 seconds; focused 119 passed. Existing world geometry rechecked 195+183 PASS.
Evidence: evidence/C6-flat-turn-preflight.json. Current working parent 786739d.
At that exact parent, catalog/voice/C0 workflows success, ordinary CI still running.
New candidate CI must be checked after push; do not transfer prior status.

Next: inspect new CI; implement the Studio Foundry flat-camera SDK bridge, then
complete the remaining C6 flat/visibility corpus and record editorial review separately. Do not mark
C6 complete from world-only metadata, unit tests or geometry checks. No independent
editorial quality, C14 or release readiness claim. ACE 47a402ba isolated candidate,
installed baseline 59e01db, HyperFrames and pins remain unchanged/read-only. No
provider calls, spend, merges, tags, releases or Campaign D. Rollback: preserve
accepted/failed media, revert only Studio feature-branch changes; never reset
dependency or user-owned worktrees.

## Historical checkpoint and superseding decisions

# Campaign C — current continuation checkpoint (2026-12-04)

Campaign ACS-C-1.0; lifecycle **BLOCKED_C5_MEDIA**. First unmet gate: C5 required
real-film media verification. Last qualified milestone: C4 within recorded typed
scope. C6-C14 NOT STARTED; no speculative implementation beyond this failed gate.
Branch campaign-c/c0-integration-baseline, draft PR #15. Exact implementation HEAD
78cce1172a7262e31ef791432b76b8ea9679a995; parent
3743abfb694632a5f506090f67ad7988b14bb14f. Resolve any later checkpoint HEAD from Git.

Complete supplied ZIP read and SHA-256 verified; byte-exact specification is in
docs/CAMPAIGN-C.md. Prepared document instructions are reference; current owner's
continuation directive supplies action authority. C0 owner scope and C1-C4 history
preserved. Existing installed ACE baseline 59e01db remains clean and unchanged;
isolated exact current pin 47a402ba is in ignored build/campaign-c/ace-c5. No dependency
source/pin/branch changes, provider calls, spend, merges, releases, tags or Campaign D.

Implemented C5 native variants, exact cast/voice receipts and explicit revisions,
scene/environment/prop admission, local voice previews, managed PNG/PCM asset
copy/provenance and portable media. Reproduced and fixed receipt tamper, malformed
lock, conflicting native identity revision, world-action overclaim and LF/CRLF
catalog identity defects. Actual production exposed an inherited fractional-frame
fade bug; frame/sample-aligned assembly repair is in HEAD, film cache stage 4.
Existing A verifier and thresholds unchanged. Tiny real-FFmpeg reproducer fails
before repair; actual reassembly passes dialogue/audio_mix/subtitles afterward.

**Blocking observation:** three fresh representative preview films (plus one
reassembly of existing renders) remain unpublished. At 1080p and maximum admitted
350-unit speaking height, Amira scene-2 mouth contrast is 4.99 < unchanged 5.0
minimum, correlation 0.904. All other applicable checks pass, as do the other three
speech lines. This is FAIL, not rounded into PASS and not proof of an ACE or verifier
root-cause defect. Failed generations and frozen pixels retained. No more rendering
or fixture selection to seek a passing score. Need independent fixed-pixel/oracle
investigation before a justified production/measurement repair and qualification;
do not substitute a character, omit the line or weaken the gate to advance.

Evidence: C5-EVIDENCE.md; sanitized actual-generation receipts in
evidence/C5-media-78cce11.json (three fresh films, one reassembly, zero published).
Same-assistant visual contact-sheet inspection is not independent editorial review.
Windows offline configuration/monitoring is not enforced isolation.

Exact 78cce11 hosted units: Windows 691 passed/11 skipped; Linux 684 passed/18 skipped,
702 collected each, zero failures. Native catalog/variant workflow 47291754486,
C0 paired 47291754485 and voice-only 47291754496 success. Full ci 47291754490: all seven jobs success. Cold/warm E2E Windows and Linux each
8 passed/zero skips (1421.85s and 1555.29s); each offline job 1 passed/zero skips,
with the other platform's test explicitly deselected. C0 paired artifact independently
downloaded/hash-checked and comparison PASS. These results qualify exact production
code 78cce11, not the failed C5 preview or any release claim.
Local broad working candidate: 690 passed/11 skipped; final cast/transition focus
17 passed. Latest reporting-only fix: two narrow tests pass, actual failed completed
film count/status preserved, private verification detail excluded from public record.

Checkpoint parent 46e087b4515ce96840fe27281ff24972b5f94168 contains the reporting-only
correction and two tests (19 combined focused tests passed). Current HEAD is the
following evidence checkpoint; resolve it from Git. Production files and lock are
byte-identical to qualified 78cce11. Pending operation at write: push checkpoint;
then inspect any newly triggered CI without transferring exact-head status. C5
remains BLOCKED regardless of green CI. No local processes or renders pending. Rollback: preserve original/failed media and old cache
entries; revert only feature-branch Studio changes if needed, never reset main or
user/dependency worktrees. Campaign C14 is not achieved; no readiness/release claim.

## Historical checkpoint and superseding decisions

# Campaign C — C0 prerequisite recovery checkpoint (2026-12-03)

Lifecycle: **BLOCKED at C0**. Owner activated Campaign C with explicit branch-only write scope, no merge, no auto-merge, no release/tag, no existing branch modification and no writes to dependencies. Activation is not final B12 acceptance. C0 documentation only; C1–C14 not started. Campaign D forbidden. Preserve all earlier instructions and evidence.

## Recovered identities and evidence
- Baseline Studio main: 95a5dffe157edd4888dd2105f3fd1df8b06e5452; PR #14 merged from 19fcc68886aa4e5b00884e569b2fba9f29b7bb3e.
- This new branch: campaign-c/c0-integration-baseline, created at exact Studio main above. Resolve actual checkpoint HEAD from Git rather than a self-referential hash.
- ACE main: 61617d2d347410602b797a88677d6cb200b8d7a8; PR #19 merged. Actual Studio lock selects 47a402ba45d2af7a6d1b26669025c79fb0835eb2; GitHub compare reports two commits ahead, zero behind, empty file diff. No pin changes.
- HyperFrames optional source checkout: da8c087c2e9a1455a067262f6086d419ddab58f9; production npm CLI 0.9.52. Lock blob dd4c926a4be8e6e1bb1e17a731d82b7abea9a380. Kokoro-onnx 0.6.1, Rhubarb 1.14.0, FFmpeg 9.1, Python 3.11, Node >=22, GSAP 3.15.1. Actual tool fingerprints remain to be collected in C0 isolated runtime.
- A10 accepted within owner-amended scope: PR #10 merged e4e8751709da6f0ef206b078a887e05c1ad4e953; PR #11 owner-approved version bump merged 4b6603a226f3c9b22af156b3bd9c5dcebcc31dbc. A10 handoff documents 380 pass / 11 skips locally; historic fresh-provision CI 46854200574 independently inspected: six successful jobs. A long-film scope was reduced by owner; do not infer 5/10/30-minute qualification. Windows offline monitoring is not enforced isolation.
- Exact Studio main push CI [47179897912](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47179897912): seven completed successful jobs observed directly, classifier, Windows/Linux unit, Windows/Linux cold+warm E2E, Linux enforced offline, Windows monitoring. Historical scoped recovery [47144968792](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47144968792): five success, one skipped duplicate cold/warm matrix job; earlier [47129452444](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47129452444) had Windows offline provisioning failure; preserve historical failures and distinct revisions.
- ACE full upstream run 47128338555 success at 1187f6e3 (149 scenes reported; distinct revision); guarded recovery 47144951354 check success, two optional scoped jobs skipped; 47144951753 two platform integration jobs success. ACE main push 47179852945 observed in progress. Do not equate any of these with final artistic acceptance.
- Character gallery PR #20 open draft, head 789693aa00d97047d0c7db08d0620f7aa9c081b2. Dedicated gallery run 47181781451 job successful, artifact foundry-gallery-evidence ID 15762962200. General check 47181781096 observed in progress. Gallery is separate and not adopted; not evidence of final B12 or full-film review.
- HyperFrames fork main CI, regression, Windows render, docs, CodeQL, preview regression and player performance workflows observed success; Publish catalog workflow 46282409340 failed. Fork is optional source, not a substitute for production lock. No fork actions taken.

## Gate ledger
| Gate | State | Basis |
|---|---|---|
| A10 owner acceptance | PASS (bounded) | Studio PRs 10/11 and A10 evidence; personal local use |
| B12 integration baseline | PARTIAL | Merged PRs 19 and 14; Studio exact main green |
| B12 final acceptance | BLOCKED | Both merged PR descriptions explicitly exclude final artistic/production acceptance |
| C0 exact source compatibility | UNVERIFIED | No fresh paired six-fixture old/current pin run in this session; no full frozen visual parity closure |
| C0 capability inventory | PARTIAL | ACE-CONTRACT.md and FOUNDRY-ADAPTER.md inspected, full capability digest not collected |
| C0 license | PARTIAL | Notices reviewed; personal-use-only owner decision retained; no distribution or commercial-ready claim |
| C0 independent rendered evidence | UNVERIFIED | Existing documented films, not freshly decoded by this session; no independent editorial replication |
| C0 exit | BLOCKED | B12 approval/coverage and exact compatibility required |
| C1–C14 | NOT STARTED | Sequential dependency on C0 |

## Observed capabilities and limits
Existing produce command, schema and verifier are authoritative. ACE documented pinned core/species/visual/mechanical definitions and environments, wardrobe overrides that preserve identity, six mechanical action families (idle/walk/turn/signal/reach/mood), actual local Kokoro/Rhubarb/HyperFrames/FFmpeg production. Species speech and mechanical dialogue unsupported; native-world mixing restrictions and bounded mechanical tracks; camera/acting production coverage still open. Historical local films reported in PR #14 / Foundry adapter: legacy hello, Amira/Fern 18.833s, classroom 7.2s, both robot families 27.9s and 22.25s costume film. Reports are historical, not new C0 outputs. Do not use a portrait gallery as artistic acceptance of full films.
A10 frozen reference oracle: tests/fixtures/reference/SUITE.json (six fixtures), scripts/reference_suite.py check; use actual installed pin and isolated previous pin 59e01db29626fd90a265a8d4b5b30b45a7c4f133, retain outputs and comparison differences. Independent expected cues, cast, events, duration, audio, geometry, SRT, old script semantics. No model calls on produce/replay/validate/inspect. Keep Windows monitoring vs Linux enforced boundary.
Static discrepancy to inspect later (not a proven functional defect): aether.lock.json engine field 0.1.0 while pyproject version 0.2.0; pyproject dev pytest 8.4.2 vs A10 handoff pins 9.0.3. Reconcile semantics and executed dependency versions without gratuitous changes.

## Reconciliation decision (proposed; no existing instruction file overwritten)
Existing AGENTS.md INV-01 through INV-10, CLAUDE.md A contracts, and A/B histories remain in force. A/B-specific old resumption pointers are historical for C; use this STATE.md for Campaign C on the new branch only. Earlier B write authorization does NOT extend into C: both dependencies read-only. Add C-specific contracts after C0 preconditions are met: provider-neutral optional planning for Gemini/OpenAI/Anthropic/configured local and manual/replay; data-only schema/capability-limited outputs; persistent hard budget/no egress without explicit opt-in; immutable approval and revision digests; independent media vs editorial gates; local UI loopback/CSRF/origin/path safeguards. No changes to prior thresholds. No merge on green CI. Preserve personal-use-only license decision. Reconcile full supplied AGENTS.md and CLAUDE.md additively and copy docs/CAMPAIGN-C.md only after prerequisite disposition; archive remains source of truth.
Source archive SHA-256 2fd057d2f55ac8bbc24672105d7c2322f6a4b403ded02843cd0c32573928ad30; specification SHA-256 3fcb8e53a6268e057e74c44441ad6cf42295ae98310ebd4bc35fb54633019f72. Entire supplied specification and instructions inspected from staging; no overwrite.

## Blockers and next action
1. Final B12 qualification and owner acceptance are expressly outstanding in character-skill-build PR #19 and Studio PR #14. Recover outstanding frozen visual parity, catalog/English/artistic review, camera/acting production coverage, final qualification/handoff. A gallery check is not sufficient. C write scope cannot repair fork-side deficiencies; separately authorize predecessor closure or provide accepted revision-bound evidence. Do not weaken the gate.
2. Native git ls-remote in local execution environment failed with DNS resolution for github.com. GitHub connector read/write is available; local clean checkout, fresh real films, dependency hashes and paired oracle cannot be executed here. No fabricated test or film. Hosted main CI inspected separately. Obtain isolated provisioned runner or owner-supplied run artifacts and verify all six legacy references against both pins plus representative Foundry films, including actual offline tests and negative controls. Collect capability export and digest; review license scope before any distribution.
3. Independent reviewer/editorial acceptance still UNVERIFIED; same-session adversarial document cross-check is not independent replication.
4. Only after B12 acceptance and C0 pass: reconcile source instructions, C1 canonical store and identity, then C2 provider architecture, continuing C3–C14 in order. No Campaign D.
Operations: C0 checkpoint branch created; this documentation-only commit records evidence, not runtime changes. No other branch, dependency, existing PR, tag or release changed. No provider traffic or spend. Rollback: leave main and dependency pins untouched; preserve checkpoint and history; no destructive operations.


## Owner acceptance supersession — 2026-12-03

Owner: "But i accept it. What i can do its merged alteady in main" followed by "Proceed". B12 owner acceptance now PASS at integrated Studio main 95a5dffe157edd4888dd2105f3fd1df8b06e5452 and ACE pin 47a402ba45d2af7a6d1b26669025c79fb0835eb2 (ACE main 61617d2d347410602b797a88677d6cb200b8d7a8). Supersedes only earlier owner-acceptance blocker; no claim that unexecuted technical/editorial tests passed. Historical B limitations remain relevant to C5–C7 and C10/C13. No reopening B branches or changing dependencies.

Lifecycle ACTIVE_C0; C0 exit UNVERIFIED pending actual compatibility. A10 and B12 acceptance PASS within stated scope. Existing main 7/7 hosted jobs passed. New C0 paired harness runs all six frozen A10 fixtures twice on each supported OS (old and current ACE pins), using current Studio and an isolated in-memory experimental lock for the old pin, strict production and existing reference suite. Exact decoded video/audio, cues, subtitles and frozen contract comparisons are conservative diagnostic gates; a difference requires investigation, not silent relaxation. No tracked dependency-lock edits. Capability inventory retains exact source registry fingerprints, current Studio public commands and library. Source hashes are not proof that every capability is supported by Studio. No full films uploaded publicly. C0 is not PASS until exact candidate evidence is inspected, inventory reviewed and incompatibilities resolved.
Native git DNS failure reproduced in this session. Hosted runner is the available real-production path. Instruction additions preserve original A/B rules; full supplied specification remains external to Git until byte-exact import is possible, with recorded digest. Next: inspect PR #15 CI and paired compatibility workflow, diagnose any differences, then C1 only on C0 exit. No provider traffic or spend.

## C0 adversarial follow-up
The comparison is hardened against equal-but-missing evidence, wrong actual dependency commit, dirty source, identical fabricated omissions, downgraded PASS to N/A, matching changed frozen frames/dialogue and mismatched decoded media. The regression fixtures are deliberately synthetic for the comparison only, not production evidence. Both hosted C0 jobs run the regression first. Doctor's raw path-bearing JSON is excluded from public artifacts; actual reference reports contain only hashes and tracked fixture data. No acceptance claim until the new exact head's required checks finish. Earlier run at 07a289b was superseded before acceptance.


## Owner C0 verification scope amendment — 2026-12-03

The owner explicitly requests one or two new videos maximum because many prior films exist and the production runtime has not changed. For the C0-only documentation and qualification diff against accepted main `95a5dffe157edd4888dd2105f3fd1df8b06e5452`, use one frozen `acceptance` film (two scenes, overlapping dialogue, silence and fade) rendered once per old/current ACE pin on Linux: two new films total. Reuse main run `47179897912` (seven successful jobs) and prior qualified media, with both-platform unit tests and exact changed-path/lock-blob guard. All other fresh paired fixtures and Windows paired renders are deferred by owner scope, not passed. The full existing CI matrix remains default for any runtime, dependency, unknown-path, different-base or non-PR change and final qualification. No production verifier or acceptance thresholds changed. Existing C0 exact paired evidence and capability review still required within the amended scope. C1–C14 remain gated on C0. This supersedes the earlier 24-render C0 plan only; C12/C13 final requirements remain unchanged.


## C0 accepted scope closed; C1 implementation started
C0 scoped qualification PASS; inspect `docs/campaign-c/C0-EVIDENCE.md`. C1 first slice: versioned envelope/structural schema, content store, CAS revisions, exact approvals, portable JSON import/export, standalone CLI and adversarial unit tests. C1 remains IN_PROGRESS; see C1-PROJECT.md for open gates. No runtime/pin changes, no merge. C2 not started.

## C1 first slice verified; closure candidate
Exact first-slice head 155f5c6a19d5865435e22237663e70acccd4029f green: 542 Windows, 535 Linux tests passed, zero failures; C0 pair intentionally skipped. Runs 47194114803, 47194114768. New additive lifecycle/migration/CLI candidate remains C1 IN_PROGRESS until CI and adversarial audit. C2 not started. No dependency writes or merges.

## C1 second batch verified; final closure hardening
At 86ae4b77e8f312ae1fa9f581486e3cddfbae73c8 both workflows green, 553 Windows and 546 Linux tests passed, zero failures. Final candidate hardens path syntax, local revision causality and imported historical run authority, with focused tests. C1 remains closure-testing until this exact new revision passes. No changes to legacy producer, dependency pins, main, or upstream repositories. C2 implementation not started.

## C1 verified; C2 started
C1 hardening candidate b0bc457621230278513079f926bdfd2ee186b0fc passed both CI workflows 47202069690 and 47202069864: 565 Windows, 558 Linux tests, zero failures; prior C0 evidence retained. C1 closure within implemented contract; later C5/C8/C10 gates retain actual capability/assets/media obligations. C2 first slice: optional REST/replay interfaces, bounded JSON, persistent reservations and ambiguity handling. See C2-PROVIDERS.md for unresolved gates. No live network/model calls, no rendering, no merges. C3 not started.

## C2 first batch verified; closure candidate
7f744cbf51c61ae3b8b1ba1c65541ceeb0629825: 583 Windows and 576 Linux tests passed, zero failures; 47203950925 and 47203950622 green. C2 second batch persists policy bindings, bounded correction/retry chains, conservative operator reconciliation, manual adapter, configuration CLI and subprocess request deadlines. C2 remains closure-testing. No live provider calls, renders, dependency edits, main writes, merges or C3 implementation.

## C2 retry timing repair
594703cd03debb5b3da71336fe9c408bffd68ac5 failed Linux unit checks (2 retry tests) while Windows passed. Root cause rounded budget duration used as retry eligibility clock. Fix uses independent persisted completion-based retry deadlines, including zero delay and fail-closed missing legacy deadline; deterministic regression tests added. C2 remains closure-testing until corrected candidate checks pass. No other campaign or main changes.

## C2 regression test portability repair
fc7e110d8ad44477055edf3793aebbac9fb823fe Linux units passed; Windows failed new regression assertion because the unmocked monotonic clock reported zero. Test now controls both clocks and exercises zero and fractional duration with exact accounting and retry-boundary assertions. Production code unchanged. C2 closure still requires new exact-head green CI.

## C2 verified; C3 first narrative slice
Exact C2 head b5c462984d08632c49d2708a2afff395da9f2782 passed 47208809001 and 47208808889: 594 Windows, 587 Linux tests passed, zero failures. C2 deterministic/offline adapter and budget gate passes within implemented scope, live provider behavior unverified. C3 staged narrative implementation starts; see C3-NARRATIVE.md. No render, no live request, no main change or merge. C3 remains IN_PROGRESS.

## C3 first batch verified; second batch
4d63e1be3b2b19866cd03f56ac2c97f6836d9326 green: 615 Windows / 608 Linux passes, zero failures. C3 second batch adds run-bound operation IDs, stage checkpoints, configured opt-in CLI, bounded corrective path, manual supersession and CAS commit, PCM measurement evidence. Actual A voice measurements and independent editorial quality evidence remain open. No renderer or dependency changes. C3 IN_PROGRESS until exact-head CI and evidence audit.

## C3 second batch verified; voice-only closure candidate
64cdd57350efbd594f9afd79d586cb03567e7bd4 green: 622 Windows / 615 Linux tests, zero failures. C3 third batch closes configured/manual review and checkpoint policy issues, extends distinct genre and adversarial provider tests, schedules one audio-only A Kokoro calibration job (nine clips, zero films). C3 qualification remains pending exact-head CI and actual calibration artifact. No C4, no main/dependency changes, no live creative API calls.

## C3 voice qualification repair
9d73f3743d8b477540912f65a4ea389ac2c7c938 passed ordinary CI and scope but failed voice-only workflow 47278577451 during lazy SSL import because socket.socket was replaced by a function. Correct with process-local audit guard preserving socket class plus existing Linux network namespace, and fresh-process regression. Pinned model/dependency verification had succeeded; no calibration artifact yet. C3 closure requires corrected CI and nine actual samples. No main changes or merges.

## C3 verified; C4 first slice
Exact d3e2116beedb406f5a958c862bfd1e66db2b2949 green (CI 47279632967: 634 Windows/627 Linux passes, zero failures; C0 scope 47279633036; voice-only 47279632928). Downloaded artifact 15814299047, verified three evidence digests and nine actual fresh CPU clips. C3 structured gate passes within implemented scope, live model editorial quality unverified/conditional; actual production dialogue reconciliation C7/C8. See C3-VOICE-EVIDENCE.md. C4 begins: pure typed event projection, separate timelines, series transactional episode history, explicit fork and context slice. C4 IN_PROGRESS. No render, no API calls, no merges.

## C4 second implementation slice
First C4 head 0f078de3b3ecc052c6848d51afd4a77f936334e0: scope and voice-only checks green; ordinary CI still in progress at initial inspection. No assertion of completed C4 verification. Re-read original uploaded spec section 7. Added historical replay by immutable accepted ancestor scene digest (no replayed effects), editorial warning acknowledgements bound to exact warning and evidence digest, explicit possession transfer preconditions, accepted-head summary context, continuity diff in preview and portable export replay validation. Independent small possession reference and historical/tamper negative controls added. C4 remains IN_PROGRESS; new historical events require branch/retcon; project/episode-scoped plan linkage and richer continuity contracts remain open. No main writes, merges, creative API calls or film renders.

## C4 possession regression fixture isolation
Exact head 7d06f7e0518b2a04742f4f4468ad88235c9640f8: ordinary CI 47281726682 failed one identical test on both platforms (Windows 659 passed, 1 failed, 11 skipped; Linux 652 passed, 1 failed, 18 skipped). C0 scope 47281726672 and C3 voice-only 47281726690 passed. The older PRECONDITION_FAILED mutant used absent character sam as the alleged prior holder; the stronger possession guard correctly rejected it earlier as POSSESSION_ABSENT. Isolate the precondition mutation using present character mia (actual initial holder is null), and retain the original absent-sam mutation as its own exact POSSESSION_ABSENT test. Existing absent-recipient test remains. This strengthens fault isolation without changing production logic, broadening accepted exceptions, or removing any negative control. New exact-head CI pending; C4 remains IN_PROGRESS.

## C4 third slice — exact project receipts and bible revisions
Exact d84fbcd91573151f276e749ea78013c936ad8779 green: 661 Windows/654 Linux passes, zero failures, 672 collected each; ordinary 47282310499, scope 47282310560, voice 47282310418. Original C4 spec reopened directly from uploaded ZIP. New immutable C1 outline/scene receipts bind exact project revision and selected scene IDs to canon scene location/cast. Local source required on linked append, replay/export uses embedded bytes. Explicit episode-specific outline/scene IDs permit independent plans without deleting immutable C1 entries. New story bible projection can be committed as a C1 revision, separate from series acceptance. No cross-store atomic claim or automatic story inference. C4 closure candidate requires exact-head tests; independent editorial quality and later compiled-action/asset semantic verification remain distinct. No media/dependency/main changes or merge.

## C4 verified; C5 first slice
Exact 8cf16260ee646043fb95589719ebedfd3182f56f ordinary CI 47283108480 green, 668 Windows/661 Linux passed, zero failures; scope 47283108431 and voice 47283108458 green. C4 implemented continuity contracts qualified within typed subset, not full production. Original C5 spec section 8 reopened. C5 starts pinned catalog export, deterministic ranking and identity/voice locks. Separate no-render catalog qualification job tests actual pinned checkout; scoped CI remains required. C5 IN_PROGRESS; safe asset import, variants and actual previews outstanding. No main/ACE modifications or merges.

## C5 actual compiler admission repair

Candidate e64b916 native CI passed; full ordinary CI still under inspection. Actual
voice previews succeeded, but the first film compile rejected fox givePaw in a
native world before any render. Preserved failure; no video produced. C5 resolver
now derives and pins the real world action admission guard rather than presenting
all rig actions as world-compatible. Fixture greeting intentionally uses supported
express(happy,1), and real-pin negative control preserves givePaw rejection.
C5 remains IN_PROGRESS; new candidate CI and one-film media gate pending. C6 not
started. No dependency writes, pin changes, provider traffic, merge or release.

## C5 media gate and inherited assembly repair

3743abf actual two-scene film failed A verification and remained unpublished.
A real fractional-frame fade defect caused 16.667 ms subtitle/audio drift; independent
FFmpeg unit reproducer confirmed it. Frame/sample-aligned assembly repair passes
67 targeted controls, and reassembly of the same rendered pixels passes dialogue,
audio_mix and subtitles. Mouth contrast still fails at the 720p preview resolution;
next actual qualification retains identities/content and uses 1080p standard output.
Original/repair failed generations retained in ignored build/campaign-c/c5-media-3743abf.
Pipeline change invalidates scoped CI: full default CI required at new candidate.
No dependency writes, pin changes, provider calls, threshold edits or published film.
C5 not closed; C6-C14 not started. Portable pinned-LF catalog correction also tested;
actual executed-byte fingerprints retained by A. Pending: commit/push repair and
full CI; one new higher-resolution preview. Rollback: preserve failed outputs and
old film cache stage; revert Studio feature-branch repair if qualification fails.
