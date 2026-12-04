# C6 cinematography and shot planning — technical qualification

C5 prerequisite was accepted by the owner on 2026-12-04 with the exact exception
in `evidence/C5-owner-acceptance-20261204.json`. That decision does not waive any
new C6 film's media check or final C12/C13 qualification.

## Native camera ingress

Studio now passes a scene's optional `cameraTrack` data to the existing pinned
ACE B119/B117 world compiler. No dependency changes, generated code, arbitrary
transforms, custom lenses or external providers are involved. Existing screenplays
retain their behavior when this field is absent.

The field requires `foundryEnvironment`. Each entry has `start`, `duration` and
`preset: {id, digest}`. Only `follow_mark` also requires `target`, naming an actual
mechanical sequence in that scene. Other entries reject a target field. There are
at most 32 entries; start and duration use seconds aligned to integer milliseconds,
duration is 0.15–40 seconds, intervals must be ordered and non-overlapping, and the
last end cannot exceed 120 seconds. Empty track means the existing static camera.

The admitted native world IDs are lateral_reveal, arc_reveal, dolly_in, dolly_out,
tilt_down, tilt_up, parallax_dolly, dialogue_reframe, inspection_path and follow_mark.
The actual native compiler verifies preset digests and samples the B9 camera bounds.
Studio's structural admission alone does not establish a valid pin, good composition,
subject visibility or perceptual quality. A pin with a syntactically valid but wrong
digest fails native compilation. Flat camera profile IDs, arbitrary fields, unsafe
code, unaligned/nonfinite/Boolean timing, missing targets and overlapping intervals
are rejected. An old generation's camera data is not silently rewritten.

## Evidence and open requirements

`evidence/C6-native-camera-ingress.json` records actual pinned compilation of all
nine non-following world profiles in one native loader, its digest, exact source
hashes, a wrong-digest rejection, and 40 passing focused unit tests. No film or
creative-provider call was made. These are ingress/compilation checks, not C6
acceptance or an independent rendered framing oracle.

| Requirement from specification section 9 | State |
|---|---|
| Strict native camera track admission and exact pin validation | PARTIAL: local unit/native compiler evidence; hosted candidate CI pending |
| High-level shot grammar, subject priority, motivated choices and approved fallbacks | OPEN |
| Actual compiler timing, bounds, intermediate sampling and subtitle-safe geometry solver | OPEN |
| Direction/eyeline/180-degree warnings and explicit creative exceptions | OPEN |
| Shot timeline preview and real-frame contact sheet | OPEN |
| Fixture corpus including portrait, moving subject, pet, narrator and offscreen speaker | OPEN |
| Independent negative framing/time controls and actual representative rendered scenes | OPEN |
| Independent human editorial review of composition/pacing | UNVERIFIED |

C6 remains in progress. C7–C14 must wait for its required gate. Next work builds
the declarative solver and its trace/pixel checks over this real native bridge;
unsupported intents must return an explicit diagnostic rather than an invented
camera behavior or a silent fallback. Rollback reverts only Studio changes and
preserves old screenplays, caches, evidence and dependency checkouts.


## Shot solver and independent checks — implementation continuation

`shot_plan.py` now maps data-only, versioned shot requests into the pinned world
camera grammar. Integer frame intervals cover the actual compiled scene without
gaps/overlap. Shared boundaries floor to native integer milliseconds (<1 ms early);
the final camera entry is capped at the authored duration so it cannot extend the
scene. Static shots hold the last native camera endpoint. Ordered subjects carry
priority; every active speech event must have an explicit on/offscreen policy.
Native easing/lighting and zero-duration cuts are explicit; unqualified blends,
custom transforms and flat close/reaction/insert/over-shoulder framing fail closed.
Seeded pan choices use stable hashing over finite pinned profiles.

An unsupported intent produces MISSING_CAPABILITY plus an exact catalog/request/shot
fallback digest. A separate CLI flag can approve that specific wide fallback;
proposal JSON cannot grant itself that authority. A changed request invalidates the
approval. Direction/axis changes and motion during speech produce visible warnings;
separate exact digests acknowledge those warnings. Neither is editorial acceptance.

`shot_context.py` reads A's actual compiled timing and native-world metadata. It
binds all compiled non-camera bytes (including dialogue, identities and assets),
and checks the loader digest. The final candidate may replace only the native
camera track. `shot_verify.py` checks conservative native face/body/action envelopes
at both sides of shot boundaries and at most 1/4-second intervals, including caption
reserve, clipping, target availability, on/offscreen policy and measured ordering
flips. Missing intermediate samples cannot pass. These envelopes do not prove
occlusion, silhouette recognition or physically accurate eyeline.

`shot_media.py` compares decoded film patches with separately captured native
composition pixels at exact timestamps. It reports fixed-coordinate MAE/P95 limits,
low-information UNVERIFIED results, shifted-reference negative controls and excluded
film-transition blends. A remains the independent audio/mouth/motion/continuity gate.
The HTML timeline/contact sheet embeds actual decoded frames, escapes authored text
and contains no executable script or remote asset reference. Local compiled HTML
retains A's trusted-project boundary; this is not an untrusted-code sandbox.

Commands: `aether project shots plan`, `check`, and `preview` (see --help). Plan/check
never invoke creative providers or production rendering. Preview reads an existing
generation, verifies its film digest and captures local reference frames; it does
not render another film. Generated proposals remain PENDING_GEOMETRY until checked.
The high-level C8 screenplay compiler and C9 orchestrator are not implied.

Local verification before media: 108 focused tests passed. Full Windows unit suite:
735 passed, 11 skipped, zero failures, 138.05 seconds. Actual native 1080p preflight
passed 195 + 183 required-subject samples (two scenes, three actors, original C5
voices/text/actions/costumes preserved). An initial qualification-script lookup
incorrectly inferred scene cache identity from metadata and found two equivalent
static entries; replaced with observation of A's actual compiler return paths.
No render occurred during that failed preflight. The final preflight uses cached
voice clips and compiled timing; one actual C6 film is pending, with original A
thresholds and no inherited C5 contrast waiver.

Full C6 remains OPEN: flat framing adapter/corpus, portrait and intentional
visibility/occlusion cases, exact-head hosted CI, real pixel/control calibration
and independent editorial review still need recorded dispositions. No C7–C14 work.


## Actual world-film qualification and causal repairs

One new native 1920x1080 film rendered both original C5 scenes; four Kokoro clips
were reused. Initial A verification passed every applicable check except scene-2
Fern motion: whole-body peak 1.976 against 2.1. All mouth checks passed (Amira
contrast 9.69 / 6.45), with no C5 waiver and no threshold changes. Failed generation
and original FAIL report remain intact. Evidence: C6-world-media-qualification.json.

The observed motion was native tail angle `duoi`, not absent animation. A9 already
measures thin human appendages in their own region, using the body's downscale and
subpixel camera compensation. Native Foundry tails had no such region. A synthetic
thin-tail reproducer failed before the repair. The same A9 machinery now includes
a visible, positive-stroke Foundry tail's full stroke/AA footprint, gated by its
own `duoi`/`duoiCong` changes. Legacy pets and all numeric thresholds are unchanged.
On the preserved native pixels Fern peak is 15.524, mean 12.809, rho 0.942. A frozen
frame under a pan is rejected (Fern peak 0.796); freezing just the tail is rejected
(Fern peak 0.904) while both humans still pass. These codec mutants are negative
controls, not fresh native renders or acceptance films. Independent synthetic and
real-pixel counterexamples now pass; the full local suite passed 738/11 skipped,
zero failures, 120.43 seconds. Focused acceptance/planning checks passed 109.

Two C6 checker defects were reproduced and repaired. A's evidence copy deliberately
omits `.aether-compile.json`; rendered-composition identity now consistently excludes
that cache bookkeeping file, while still hashing every actual compiled input. A
self-consistent loader filename/hash cannot assert native provenance: context now
rebuilds the exact native world program from its data using the trusted pinned
compiler before probing, and compares its digest/source list.

At frame zero a cold `totalTime(0)` had not initialized native camera clocks using
`immediateRender:false`. The reference camera differed from the encoded film: patch
MAE 36–50, P95 106–117. Priming at 0.000001 then returning to zero matches a normal
rewind from 8 seconds and the film (MAE 1.37–1.71, P95 3–4). C6-only framing probes
and reference capture now perform that initialization. No production frame was
changed, dropped or excluded to obtain a pass. Corrected C6 checks pass 378 native
subject samples and 39 decoded subject patches; all 39 shifted-image controls fail.
Maximum positive MAE is 1.9173 and P95 is 7, versus unchanged new-check limits
10/35. Contact sheets and old/new reports remain in ignored qualification scratch.

A read-only recheck of the same encoded film now passes all applicable A gates.
The original FAIL report is byte-identical to its recorded hash. No second native
render was needed. Portrait native compile/probe also passes 180 subject samples,
with zero additional films; portrait pixel qualification remains UNVERIFIED.
Same-assistant image inspection is not independent editorial acceptance. Full C6
is still PARTIAL: flat camera integration and remaining corpus/visibility cases
remain open. New exact-head hosted CI is required for these measurement repairs.


## Exact-commit cached publication and lightweight CLI recovery

At 2542f05653cf0cac682b2ed91fc1a3dd6cd8d1f8, a new local generation reused both
validated scene renders and the assembled film, ran the repaired A verifier, and
published as A-verified in 19 seconds. A guard forbade invoking a fresh renderer.
The MP4 hash is unchanged: e7c406bfc735668e644ad88de5243d283f085e5527b40d6185aa385f500fcd3a.
The old failed generation/report remain unchanged. Exact new report/manifest hashes
are in evidence/C6-cache-replay-2542f05.json. This is local A publication, not a
release, complete C6 acceptance or independent editorial review.

Hosted catalog job 145067562698 (run 47340726821) exposed a CLI import regression:
registering C6 commands imported NumPy even for `project cast catalog`, whose
workflow intentionally needs only Python/Node. Reproduced with real `python -S`
(disabled site-packages), two tests FAIL before repair. Move numerical checker import
inside the actual check action; 46 focused tests now pass, including both -S CLI
regressions. A complete actual 25-character catalog export with -S also passes on
pin 47a402ba, digest be920e5826a29533f31e55a40d102c1215c33370dbe4d9098b3a9fc027b55852.
No dependency installation or CI gate change masks this defect. This import-only
repair does not change rendering, geometry or numerical media checks. New exact-head
hosted CI must still be inspected; 2542f05 is not globally green.


## Flat turn adapter — bounded legacy preflight

`project shots flat-plan SCREENPLAY LIBRARY REQUEST DESTINATION` creates a separate
A-compatible draft through existing native per-turn shot hints. It binds the exact
source document/library hashes, requires one addressed directive per sequential
turn, preserves dialogue/actions/voices/cast and rejects unknown targets, stale
source, duplicate addresses and unsafe fields. The original source is unchanged.
Medium/close/full use chest/face/full primitives; reaction and two-shot use named
face targets, never a falsely claimed b10 chest-profile pin. Wide/establishing and
static holds are explicit. Unsupported insert, over-shoulder, tracking or custom
flat motion returns MISSING_CAPABILITY. No silent fallback or render permission.

The A parser now admits the native literal `shot:false` hold; true, numeric zero/one
and null remain rejected. Existing valid screenplays are unchanged. Fully static
flat directives disable the native auto camera; mixed directives remain governed
by measured native director timing/easing and automatic wide returns. Framing probes
can now report native character-shot timelines and legacy rig envelopes as well as
Foundry rigs, without changing ordinary A probe output.

Real pinned compilation exposed a distinction: the browser SDK exposes Foundry flat
cameras, but the current native scene compiler excludes `shot` from Foundry turn
admission. A first Foundry preflight failed before rendering; preserved in ignored
scratch. The adapter now returns FOUNDRY_TURN_CAMERA_BRIDGE_REQUIRED, without emitting
a purportedly executable document. A separate Studio SDK bridge is the next required
implementation; no dependency or pin edit is authorized or needed for that design.

A separate legacy fixture successfully compiled using the actual pinned engine and
two cached Kokoro clips. Native trace records a face shot starting at 0.35 seconds,
0.6-second move, then the native wide return at 9.38 seconds; scene duration 12.6.
Two actual native actor envelopes were captured. No film rendered for this preflight.
This validates the narrow compiler mapping, not final flat framing or media acceptance.
Receipt: evidence/C6-flat-turn-preflight.json. Full local suite now 750 passed,
11 skipped, zero failures, 128.92s; focused planner/parser/CLI tests 119 passed.
World film geometry rechecked after the optional probe addition: 195+183 PASS.
Full C6 remains PARTIAL and C7–C14 remain gated.


## Foundry flat SDK bridge and visibility closure — 2026-12-04

This section supersedes the earlier missing-bridge disposition. The native pin
and both dependency worktrees remain unchanged. `flat_camera.py` stages only the
camera-free native input; its packaged, content-addressed JS restores the original
data hints before the pinned `VGCharacter.conversation` call. Native `shot` owns
framing, avoid/widen behavior, timing, easing and wide returns. Studio checks exact
turn/actor mapping and unchanged speech timing before a composition can be cached.
The compile key binds both adapter source files and the camera configuration;
normal cache validation and atomic publication cover every generated file.

Only sequential flat turns without native expansion are supported. Parallel,
partner, seated-pet/entry expansion and alternate layouts are rejected. Static
`shot:false` holds remain literal false. Optional bounded native camera options
are restored through the SDK because the scene parser accepts only `kind`.
A duration-zero native cut measures 1 ms; it is not advertised as an exact zero
interval. Unknown/unsafe fields fail closed. No tracking callback, code, lens,
provider, dependency edit or silent alternative is introduced.

`project shots flat-visibility REQUEST COMPOSITION PLAN --ace-root PIN` binds a
version-1 frame policy to exact compiled bytes, canvas, fps and duration. Rows
contain id, start_frame, end_frame, subjects, offscreen, region and rationale;
optional `occluded` lists subjects intentionally fully occluded. All active visible
speakers need an explicit disposition. Detached narrators are separate from visible
actors. Existing `check` and `preview` accept these exact digest-bound plans.
Geometry PASS alone still does not establish occlusion or readable silhouettes.

The pixel gate now measures a subject's isolated silhouette against the unchanged
background, then compares its contribution to the full scene by hiding only that
subject. Required visibility needs at least 90% of the measurable silhouette;
explicit full occlusion needs at most 10%. Pixel delta is >12 grayscale units,
with at least 32 mask pixels; insufficient information stays UNVERIFIED. These
are new disclosed C6 raster checks; no A threshold changed. Real opaque-cover
controls fail the visible policy and pass only the explicit occluded policy.
A removed-subject control must fail each visible measurement. This is bounded
raster contribution, not semantic recognition or artistic judgment. It currently
covers native flat direct clip layers; world occlusion remains an explicit limit.

Seven frozen real-pin fixtures pass: close-up with captions, static group/pet,
moving speaker, intentional offscreen reaction with a native cut, detached narrator
over a set, portrait close-up and two-shot dialogue. They include 494 intermediate/
boundary subject samples and 16 native raster checks. Actual traces reject 56
planted clipping/hidden/caption/time/coverage/aspect/wrong-target/zero-duration
controls and warn on three screen-order reversals. Four actual opaque-cover cases
preserve the intentional occlusion distinction. World geometry was also rechecked:
195 + 183 samples PASS, with no new world film.

One final 21.3-second 1080p two-scene film passes every applicable A media gate.
Twelve decoded-film subject patches pass against independently captured native
reference pixels; all twelve shifted controls fail. All twelve raster visibility
checks pass (minimum visible fraction 0.99992). Film SHA-256:
`0b8c32ac256ecab6b7d5fab894d936d46a7022f46f0d242053ada757da132efc`.

The earlier flat film is retained as UNVERIFIED: its qualification script omitted
the screenplay source path, so A correctly refused authored-timeline qualification.
The corrected harness produced a separate generation with full evidence and the
same encoded MP4 digest. Two fresh flat films/four native scene renderer calls
occurred during this work; do not report only the successful run. No further film
was made to select a favorable score. Native-parser fixture failures (walk arity,
SDK camera admission and missing test placement) occurred before rendering and
remain in ignored scratch. No verifier exception or C5 waiver applies.

Local broad suite: 764 passed, 11 skipped, no failures, 191.22 s. The subsequently
added real SDK E2E test separately passed on the actual pin (39.16 s, no new film)
and is part of both supported-platform CI E2E jobs. Focused checks: 51 passed.
An isolated existing package builder produced a wheel whose new modules and JS
match the source bytes. The main venv's first wheel attempt lacked bdist_wheel;
no user environment or dependency was changed to hide that packaging-tool limit.
Evidence: `evidence/C6-flat-camera-visibility.json`; raw films, traces, controls,
contact HTML and prior failures remain under ignored `build/campaign-c/`.

| C6 gate | Current disposition |
|---|---|
| Deterministic grammar, native compilation and exact cache/provenance binding | Local PASS within admitted world/flat subset |
| Geometry/time/caption/visibility corpus and independent negative expectations | Local PASS for disclosed sampled checks |
| Actual representative films, A media gates and decoded pixels | Local PASS; world film retained plus qualified flat film |
| Portrait, narrator, movement, reaction and two-shot encoded films individually | UNVERIFIED; native raster/geometry evidence only |
| Exact candidate supported-platform hosted tests | Required after commit/push; prior green status is not transferred |
| Human composition/pacing review | UNVERIFIED; same-assistant image inspection is not independent acceptance |

The requested bridge and remaining technical visibility work are implemented.
Full C6 closure still requires the separate editorial disposition and candidate
hosted results. C7–C14 remain gated. No merge, release, tag or Campaign D authority.


## Owner preview correction — current film

The owner observed that the 21.3-second qualification film repeated “Hello, Fern”.
The fixture authored the greeting in both scenes. Its second occurrence was removed;
the two-shot corpus fixture retains its independently explicit two-person dialogue.
The corrected 15.541667-second film contains one greeting and River's reply. The
first native render was reused; only the changed second scene was rendered again.
Every applicable A gate, twelve decoded patches/shift controls and twelve visibility
checks pass. Corrected film SHA-256:
`870236a548f17bc156c85ede7fe58391f2228cbca7ee9d9bab043c6d963e2ba3`.

This is a new fixture revision: current geometry workload is 425 subject samples
(the shortened group has 111 instead of 180); the seven-fixture raster/control
counts are unchanged. Six effective fixture documents and all production source
hashes match the preceding candidate. Earlier films, reports and the 494-sample
receipt remain unchanged. This owner feedback led to one additional film and one
native scene renderer call; cumulative flat work is three films/five renderer calls.
No runtime, verifier, threshold or dependency changed. See
`evidence/C6-owner-dialogue-correction-20261204.json`. Exact new-candidate CI and
human editorial disposition of this corrected film remain separate open gates.
