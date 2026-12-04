# C6 cinematography and shot planning — in progress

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
