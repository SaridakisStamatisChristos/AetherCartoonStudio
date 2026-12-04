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
