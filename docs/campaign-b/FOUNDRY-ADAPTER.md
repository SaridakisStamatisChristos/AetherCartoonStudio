# Foundry adoption slice

Library entries may select `foundry` instead of `rig`/`species`. Its value is the
immutable `{kind, characterId, revision, digest, definition}` output of the ACE
`foundry/b11-cast.mjs pin <definition.json>` command. Keep `height`, Kokoro `voice`,
`speed` and `lang` in the Studio library. Voice provider selection remains Studio's
responsibility. A complete pinned human definition may speak; species speech is
rejected before TTS. Core, species, visual and mechanical pins share this envelope.

Studio independently validates the envelope, identity/revision and SHA-256 using
ECMAScript canonical number spelling, without importing or executing code from a
definition. The engine compiler validates the complete rig, asset and action
contracts. Unknown or invalid features cannot become a published verified film.
Node is required when reading Foundry libraries, including standalone verification.

In this slice, per-scene placement supports `name`, `x`, `z`, `faces` and `side`.
Identity and morphology come from the pinned library definition. An explicit
`costume` pin may change wardrobe as described below. Scene actions retain the
engine's capability checks. Camera tracks remain active integration work.

A scene may instead select `foundryEnvironment`, the pinned output of
`node foundry/b117-world.mjs environment classroom 16:9 day`. Its aspect must
match the canvas. Every actor then uses `{"name":"amira","mark":"center"}`;
native marks are `center`, `partner`, `seat` and `interaction`, with library
heights from 100 to 350 world units. Legacy backgrounds/layout/camera/props/sounds
cannot be mixed with this environment. Actual geometry remains the engine's
responsibility; Studio compares the observed environment definition's independent
digest and selection with the authored pin. The DOM probe recognizes native set
hosts by their existing `data-name` as well as ordinary hosts by ID. Rig creation
is observed after attachment, so late-connected native actors are included.

The saved `library.json` preserves complete pins; manifest cast IDs use stable
Foundry identity IDs. Compiled evidence includes the engine's content-addressed
cast loader and metadata. Continuity verification observes actual factory returns
in a disposable page, compares their definitions and visual selections with the
library, and binds their generated registry IDs to timeline sequences. Existing
mouth, motion, audio, caption and publication checks still apply. Definition
identity checks alone do not prove artistic distinctness or all visual geometry.

Dependency fingerprints include Foundry module/catalog bytes and Node's executed
version, so changes invalidate compiled caches and strict mode rejects relevant
dirty dependencies. The installed legacy engine and tracked dependency pin remain
unchanged until candidate adoption is qualified.

Observed Windows smoke on engine `1dc791a558c33487d19943cdab85db2f47e108fb`:
an 18.833-second two-scene film with Amira Sable, Fern the red fox, English Kokoro
speech and Rhubarb cues passed every applicable verification check. The continuity
contact sheet was visually inspected; both identities and grounded placement persist
across scenes. This is a same-agent inspection, not owner artistic acceptance or
an independent final B12 review. Raw output is retained in the ignored local
`reports/a10/campaign-b-20261203/foundry-film/` evidence directory.

A separate actual 7.2-second classroom film with local speech passed every
applicable verifier using a pinned environment and named actor mark. Its rendered
continuity image was inspected. World schema/continuity positive and corrupted
selection/geometry tests pass alongside legacy screenplay validation (104 tests).

## Intentional costumes

A Foundry placement may explicitly contain `costume`, another complete core or
visual pin of the same character. Flat scenes and native world marks support it.
For example, `{"name":"amira","x":960,"costume":{...}}` uses the full pin
envelope shown above. The published screenplay preserves that complete pin;
the native compiler receives only its effective `foundry` definition.

Only wardrobe, the derived asset list and revision may change in a core
definition. Morphology, voice metadata, capabilities, seed, provenance and
identity fingerprint remain equal to the library definition. A visual pin may
change clothing and accessories while keeping its hair, facial detail and
expression selection fixed. The native engine still validates all catalog
digests and slot compatibility. Legacy actors keep their existing `wears`
contract; mechanical actors cannot receive a costume override.

The manifest records effective pin headers by scene in `appearance_pins`.
Verification derives expectations from the screenplay/library snapshots and
compares actual factory definitions and selections with each scene's effective
pin. Missing or altered costume provenance fails verification. Older Foundry
generations without costumes remain supported without the new optional field.

## Mechanical actors

Pin a robot using `node foundry/b117-world.mjs pin-mechanical definition.json` and
place that pin in the Studio library's `foundry` field, with a height from 100 to
300. Mechanical actors do not have a voice and cannot own native dialogue turns.
The world still requires at least one pinned native human/animal actor.

The screenplay lists the robot with its library name and explicit track:

```json
{"name":"robot","mark":"partner","steps":[
  {"start":0.2,"duration":1.2,"action":["walk",40]},
  {"start":1.5,"duration":1.0,"action":["signal"]}
]}
```

Tracks have 1–32 sequential, non-overlapping steps, millisecond-aligned timing,
0.5–8-second durations and a 120-second maximum endpoint. Actions are `idle`,
`walk`, `turn`, `signal`, `reach` and `mood`; the compiler retains its family,
travel-corridor, reachability and capability checks. Studio derives the native
`mechanicalCast` from library pins; a screenplay cannot inject replacement identities.

Verification independently derives travel, heading, wheel arc and gripper targets
from authored steps, checks joint lengths/limits and the ground projection, and
compares the observed actor and environment definitions with their pins. Both
mechanical families participate in decoded-pixel motion verification, including
separate arm/leg/wheel/eye/expression/antenna regions. Their pose coordinates and
expression fractions use a separate `.01` sampling floor above five-decimal probe
precision; all calibrated legacy pose and decoded-pixel thresholds stay unchanged.

Foundry human mouths are rectified into their observed SVG local plane, including
every outline/stroke and antialiasing margin. This removes head rotation/shear and
face-background dilution from measurements. Legacy mouths retain their calibrated
method; both use the same correlation and contrast acceptance thresholds. Missing
or invalid transforms remain unverified. Analytic pixel-plane tests cover scaling,
rotation, bounds and invalid transforms.

Observed on engine `7da1722347e7aeaed6c61d78fbf692476cba2c2c`: a real nine-scene
27.9-second film covers both robot families and all six actions, including four
moods. All 18 robot motion checks and physical/identity checks pass. The original
failed generation and measurement reports are preserved; the repaired verifier
accepted the same rendered pixels, then production published a separately verified
generation using validated caches. Frozen and panned-frozen counterexamples fail
all 18 robot motion checks and the mouth check; delayed cues also fail. Legacy
hello, human/fox and classroom films revalidate. These are local Windows observations,
not final Linux, artistic, full-English or B12 acceptance.
