# C5 requirement and evidence ledger (2026-12-04)

Source: original specification section 8, `docs/CAMPAIGN-C.md`. Parent candidate:
`9d259c6c63fc2500a730044e16f6d5b2be159f1f`. Branch/PR: campaign-c/c0-integration-baseline,
[#15](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/15).

Inspected prior exact-head CI: [ordinary](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47286690582)
672 Windows pass/11 skip and 665 Linux pass/18 skip, no failures, 683 collected each;
real [catalog export](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47286690742)
PASS (25 pinned definitions, base catalog f31a4e41c0bdffe7ba92b16ee6c2996c9d8d33a24e407272cd702a3c5d722e4f).
C0/voice workflow conclusions also success. Cold/warm/offline repeats skipped under
existing additive scope, not newly executed. New candidate evidence cannot inherit
these counts. C0-C4 prior bounded qualification preserved.

| Requirement | Implementation / acceptance evidence | Current gate |
|---|---|---|
| C5-01 exact pinned catalog and finite resolver | cast_catalog.py/mjs; exact native checks; stable selection tests | local native PASS; new CI pending |
| C5-02 validated deterministic foundry variants | seeded/wardrobe/visual requests through pinned ACE functions; invalid native outfit control | all three local native modes PASS; exact-head CI pending |
| C5-03 identity/voice locks and explicit cast edits | receipt revalidation, cast_project.py, exact revision reapproval tests | focused local PASS; actual scenes pending |
| C5-04 installed local voice previews/cache | cast preview via A SpeechEngine, engine/model hashes, warm replay comparison | real samples pending |
| C5-05 sets/props/anchors/size/clearance | cast_scenes.py; native dimensions; collision, anchor/digest/access controls | focused local PASS; motion/framing C6/C7 |
| C5-06 safe local asset ingress and original provenance | project_assets.py; independent tiny PNG/PCM fixtures, corruption/rights/links/root/parallel controls | focused local PASS; owner rights are attestations |
| C5-07 immutable media and portable export/import | project_store.py integration; missing/corrupt blobs, source preservation, precreation rejection | focused local PASS |
| C5-08 multi-character/nonhuman actual scenes | c5_qualify --render, unchanged A media gates and actual frame inspection | UNVERIFIED, required before C6 |
| C5-09 existing CLI/schema/offline CPU guarantees | additive CLI, old tests, exact package-data guard, provider-free script | new exact-head tests pending |

Two reproduced first-slice defects: a changed voice with unchanged actor identity
receipt was accepted by scene validation; a malformed actor row raised TypeError.
Regression run: 2 failed/6 passed before repair; 8 passed after repair. Validation now
reconstructs the actor binding before scene access and rejects malformed rows at the
boundary. Independent media fixture tests also reject equal-valued Boolean metadata.

Final focused continuation checks: 75 passed, zero failures (Windows Python 3.11.9,
pytest 9.0.3, 8.77 seconds). Earlier whole-suite run passed 684/11 skipped in 125.23
seconds while the working candidate was still being audited; it is not exact-final-SHA
evidence. Supported-platform exact-head CI remains pending.
Local native command without --render passed actual pin 47a402ba45d2af7a6d1b26669025c79fb0835eb2;
no film was produced. Default installed baseline remains untouched at 59e01db.
Isolated candidate checkout lives in ignored build scratch. No provider traffic/spend.

Initial wheel check failed because the existing environment lacks bdist_wheel.
A separate disposable build environment with wheel 0.45.1 successfully built the
package using --no-index --no-deps --no-build-isolation; user runtime was unchanged.
Wheel d2d7bbce2f62aa19813fdb6f13615ad00131f4e54d2ff8161ee9b4507a48f93e
(source before final audit additions). This is packaging evidence, not final candidate
install qualification. Real preview and supported-platform new CI are next gates.

Limits: same-assistant review is not independent replication/editorial acceptance;
no live provider behavior or artistic quality qualified. Native scenery does not
imply handheld interactions. Imported artwork is PNG-only; pronunciation rewriting
unsupported. Full final C12/C13 qualification remains required. No merge/release/tag.

## First real compile finding

At exact e64b916fa4273718208c8c19a78b2916adf7906d, actual CPU voice previews
succeeded, then native compilation rejected `givePaw` in a pinned world scene:
`world native action not qualified: givePaw`. No video rendered. Private failed
candidate and logs retained in ignored build/campaign-c/c5-media-e64b916.
Root cause: rig capability export was broader than the scene-specific compiler
admission guard. Earliest invalidated phase: C5 effective capability specification.
Repair derives the actual allowlist from the pinned tools/scenelib/world.py AST,
binds its source digest in the catalog, filters native-world selection and rejects
world-incompatible actions at scene binding. No dependency or media gate changed.
A real-pin negative control now requires givePaw to be missing in native-world mode.
The authored qualification fixture explicitly uses native express(happy,1) as the
fox's greeting response; full givePaw remains a flat-scene capability, not a world
claim. Existing failed attempt is not relabeled PASS. New exact-head CI/media needed.

## Real film exposed inherited fractional-transition assembly defect

At exact 3743abfb694632a5f506090f67ad7988b14bb14f, two actual scenes rendered
(1280x720/24 fps, 164-second cold run). The first complete film failed dialogue,
audio_mix, subtitles and mouth; it was retained under failed/, never published.
Subtitle error was exactly 16.667 ms. Existing A oracle rounds 0.4*24=9.6 to ten
blend frames; assembly had used unrounded 0.4 seconds for audio and subtitles.
Independent real-FFmpeg 64x64 synthetic codec-parts reproducer failed the 0.4 case
and passed the integral 0.5 case before repair. The repair uses one integer-frame
schedule for video, subtitle offsets and fade duration, corresponding nearest
48 kHz sample count for audio; sub-half-frame fades execute as cuts. Authored
seconds remain unchanged in the screenplay; effective transition fields document
the boundary. Film cache stage increments from 3 to 4, preserving earlier entries.
No verifier or acceptance threshold changed. Real tiny codec parts are unit-test
signals, not cartoon acceptance films.

Targeted transition and A acceptance controls: 67 passed. Reassembling the same
actual rendered scene bytes with the repair (zero new scene renders, 18 seconds)
passed dialogue/audio_mix/subtitles and all other gates except mouth. This is
observed causal evidence for the timing repair, not full film acceptance. Original
and reassembled failed generations preserved. Full existing CI is required because
pipeline.py changed; the additive scope classifier must now return full-ci.

Remaining mouth finding: the 1280x720 preview has a roughly 60-pixel face and 22x9
mouth patch; Amira contrast 4.75/3.60 versus unchanged minimum 5.0. No relaxation.
The next qualification uses the same identities/voices/lines/sets/costume at
1920x1080 standard output to test adequate measurable pixel coverage. Until that
actual candidate passes, C5 remains IN_PROGRESS. No artistic acceptance inferred.

Portable catalog correction: Windows CRLF world.py hash 9c587f8a5234421c2e02febf1ddf25f87c687b78549fb0dd7dbc862d620d5dda
versus pinned LF blob 13b46f941bc98624e19e577986948544567d56ee59eded2827a10fb867f0dceb.
Observed bytes are LF-equivalent. Catalog identity uses the exact pinned LF source,
requiring actual checkout bytes to differ only by CRLF normalization; other edits
fail even if Git flags obscure them. A continues to record executed-byte hashes.
LF/CRLF metamorphic test and source-edit/unknown-admission controls pass locally.

Post-repair causal mouth check: both River lines now PASS (r=0.98); both Amira
lines still fail contrast (4.75 and 3.56), while correlation passes (0.848/0.829).
This separates the repaired timing cause from the remaining sampling/contrast
finding. No second renderer invocation was used for this diagnosis.

A further cast negative control reproduced conflicting native ACE revisions under
different story IDs being accepted; lock_cast now rejects ACE_IDENTITY_CONFLICT,
matching the actual pinned native compiler's identity join. Targeted final cast
and fractional-transition tests: 17 passed/zero failed, 9.23 seconds. Broad local
suite pending. Prior 3743abf ordinary CI 47290501114 plus C0/voice/native workflows
all success; superseded by runtime repair, not transferred as new-candidate PASS.

## Current disposition: BLOCKED_C5_MEDIA

Exact runtime candidate 78cce1172a7262e31ef791432b76b8ea9679a995. Required
C5-08 media gate FAIL; C5 not closed and C6-C14 not started. No final release or
commercial-readiness claim. Fixed pixels, source snapshots and failed generations
are retained; see evidence/C5-media-78cce11.json for actual hashes and measurements.

Three fresh local preview films were rendered, exceeding the initial two-preview
plan only for a separately explained final native-height legibility experiment.
One additional film generation reassembled the first render set without new renders.
Zero films published. The 1080p/260-unit attempt passes 13 checks, has sfx N/A, and
fails Amira scene-2 contrast (4.69). Final staging variant keeps every line, identity,
voice, set and costume, uses native speaking height 350, and still fails that line
(4.99 < 5.0; r=0.904; patch 43x18). Other three lines pass (r>=0.933). No rounding,
threshold reduction, character substitution or omission. Larger staging did not
resolve the gate; stop further render guesses. The evidence does not establish a
root-cause defect in ACE or the verifier. Independent fixed-pixel/oracle investigation
is required before a justified repair; human artistic approval cannot waive A gates.

Qualification reporting defect found: the early failure handler recorded zero films
when Producer had completed an unverified film. Historical raw report preserved,
counts corrected in the sanitized generation ledger. The reporting-only repair now
persists actual count 1, FAIL status, publication state and individual gate statuses
before nonzero exit; raw private details remain outside the public record. Two narrow
mocked reporting tests pass; these mocks are explicitly not media acceptance evidence.

Exact hosted unit job logs at 78cce11: Windows 691 passed/11 skipped (133.69s), Linux
684 passed/18 skipped (72.04s), 702 collected each, zero failed. C0 paired run
47291754485, pinned native run 47291754486 and CPU voice run 47291754496 success.
Full ordinary run 47291754490 has both offline jobs success (Linux enforced isolation,
Windows monitoring), while cold/warm jobs remain under inspection. No full CI PASS
until those jobs complete. None of these technical results overrides the failed C5
preview. Earlier qualified C0-C4 scopes remain recorded, not silently reopened.

Downloaded and independently inspected exact 78cce11 C0 paired artifact 15820068351:
archive SHA-256 73a7c860c63f9741b7f87fa1f70338fded2f2a01ddba2fbb798bd49e5a5b9ccd
matches the GitHub artifact digest. comparison.json status PASS, failures=[],
acceptance differences=[]; scope remains owner-approved Linux one-fixture pair.
Other five fixtures and Windows pair remain explicitly deferred, not passed.

## Full production-code CI closed; C5 media still FAIL

Exact 78cce1172a7262e31ef791432b76b8ea9679a995 ordinary run 47291754490 completed
successfully with all seven jobs executed/successful. Windows E2E: 8 passed,
zero skips, 1421.85 seconds. Linux E2E: 8 passed, zero skips, 1555.29 seconds.
Each platform offline job: 1 passed, zero skips, one other-platform test explicitly
deselected (105.69s Windows monitoring; 126.37s Linux enforced isolation). Unit
counts remain 691/11 Windows and 684/18 Linux. No failures. Paired, voice and native
workflows also completed successfully. Baseline compatibility is technical evidence,
not C5 media acceptance. The failed contrast observation remains unchanged.

Reporting/evidence checkpoint parent 46e087b includes no production-code or dependency
change relative to 78cce11; only qualifier failure accounting, two reporting tests,
state and sanitized evidence. Combined cast/transition/reporting local check: 19
passed, zero failures, 9.06 seconds. New remote checkpoint CI remains unverified
until inspected; no final Campaign C or release-candidate qualification claimed.

## Owner disposition superseding the C5 continuation block — 2026-12-04

C5 is accepted with one **USER_ACCEPTED_DEVIATION**. The owner explicitly accepts
the reported Amira scene-2 contrast 4.99 versus 5.0 for the exact height-350 film.
This is grayscale contrast, not milliseconds. The original automated verdict stays
FAIL; it has not been repaired, rounded into PASS or relabeled as technically verified.
The decision receipt in `evidence/C5-owner-acceptance-20261204.json` binds all five
original artifacts. Each digest was rechecked against preserved bytes at acceptance.
The failed generation and absent CURRENT pointer remain untouched. No new film,
provider call or threshold edit was needed. Future films retain the normal gate.

C5 requirement disposition after the original evidence ledger above:

| Requirement | Final C5 disposition | Evidence |
|---|---|---|
| C5-01 exact catalog/resolver | VERIFIED within recorded native admission | cast catalog tests; real pinned catalog workflow |
| C5-02 deterministic variants | VERIFIED for seeded, wardrobe and visual safe data modes | native variant workflow; invalid-outfit controls |
| C5-03 cast/voice locks/revisions | VERIFIED | identity/voice tamper and revision controls; preserved two-scene film |
| C5-04 voice previews/cache | VERIFIED for installed CPU voices | actual Amira/River Kokoro previews and warm-cache digest equality |
| C5-05 sets/props/anchors | VERIFIED for recorded placement/scenery contract | bind_scene controls and actual park/home scenes; action/framing C6/C7 |
| C5-06 asset ingress/provenance | VERIFIED for bounded PNG/PCM and owner rights attestations | corruption/path/license/parallel controls; no external rights guarantee |
| C5-07 immutable media/portable bundles | VERIFIED within recorded format limits | export/import, missing/corrupt/link controls |
| C5-08 actual multi-character/nonhuman scenes | USER_ACCEPTED_DEVIATION | exact two-scene height-350 film; one accepted mouth-contrast FAIL; other applicable checks PASS |
| C5-09 existing CLI/offline CPU | VERIFIED within prior A/C platform scopes | exact 308bb7a ordinary CI 47296259555 all seven jobs success; native/voice/C0 workflows success |

Source ZIP/specification and original raw/sanitized failure evidence are unchanged.
The older statement that human acceptance cannot waive this continuation gate is
superseded by this current owner decision. Independent editorial judgment and final
C12/C13 qualification remain UNVERIFIED. Next milestone: C6 cinematography/shot planning.
