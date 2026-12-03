# Foundry adoption slice

Library entries may select `foundry` instead of `rig`/`species`. Its value is the
immutable `{kind, characterId, revision, digest, definition}` output of the ACE
`foundry/b11-cast.mjs pin <definition.json>` command. Keep `height`, Kokoro `voice`,
`speed` and `lang` in the Studio library. Voice provider selection remains Studio's
responsibility. A complete pinned human definition may speak; species speech is
rejected before TTS. Core, species and visual pins share this envelope.

Studio independently validates the envelope, identity/revision and SHA-256 using
ECMAScript canonical number spelling, without importing or executing code from a
definition. The engine compiler validates the complete rig, asset and action
contracts. Unknown or invalid features cannot become a published verified film.
Node is required when reading Foundry libraries, including standalone verification.

In this slice, per-scene placement supports `name`, `x`, `z`, `faces` and `side`.
Identity, morphology and wardrobe come from the pinned library definition; a
per-scene override cannot silently change them. Scene actions retain the engine's
capability checks. Mechanical tracks and costume changes remain active integration
work rather than silently ignored properties.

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
