# Character-engine dependency contract (A10 freeze for a future ACE fork)

This preserves Studio's A10 requirements from the original `59e01db` dependency.
The Campaign B integration branch selects character-engine candidate `1187f6e3`.
Its additive pinned character, environment, mechanical and costume contracts are
documented in [FOUNDRY-ADAPTER.md](campaign-b/FOUNDRY-ADAPTER.md), with independent
verification and compatibility tests. Candidate adoption remains provisional
until the remaining [B12 gates](campaign-b/STATE.md) close. The owner's current
Campaign B request authorizes that scoped fork/integration work; no merge or
release follows from this contract.

## 1. Inputs the engine gives the compiler

`tools/scene.py <build>/src/scene.json --force -o <tmp composition> --cues <backend>`, run in the checkout, with the
engine's environment (offline variables when `--offline`; Windows compatibility shim, `compat/win/`).

- `scene.json`: the screenplay scene after validation (`aethercartoon/screenplay.py`). Pass-through scene keys:
  `seed gap background props camera captions layout set sides marks sounds hook` (`music` is rejected).
- `characters[]`: `name`, `id` (person rig) or `species` (pet), `height`, `wears` (library default) and placement
  keys from the screenplay. **The upstream `voice` key is never set.**
- `script[]` turns: keys `who say do shot mood show enter exit view phone toast popup mark lamp power sky dur`, nested
  `together`. Every spoken turn gets `"audio": "voice/<who>-<hash>.wav"` (Kokoro WAV, 24 kHz mono 16-bit PCM, written next to
  the scene file). `do` lists action names (at most 32); the engine does not interpret them; the compiler validates
  them against its action catalog (`tools/action-catalog.json`, part of the compile fingerprint).
- Assets: copied by value under content-addressed names into the build folder (A2); images
  `png jpg jpeg webp gif svg`, sounds `wav`; references rewritten to those names.
- `--cues <backend>`: `rhubarb` (pinned Rhubarb 1.14.0, `RHUBARB_EXE` set by the engine), `spectral` or `amplitude`.
  The compiler must use exactly that backend and record it (checked: `pipeline._check_cue_backend`).

## 2. Outputs the engine and verifier read

| Artifact | Contract |
|---|---|
| `index.html` | One root element with `data-composition-id`, `data-width`, `data-height`, `data-duration`; clips `.clip[data-start][data-duration]` (`<audio>` per line and per sound, `data-volume`); `#caption` for burned-in captions; no network references (offline audit). Must load from `file://` with GSAP and the runtime bundled next to it. |
| `timings.json` | `duration` (seconds, equals `data-duration`) and `lines[{start, end, text}]` in script order. |
| `<key>.cues.js` | `window.VOICE_CUES["<key>"] = {"metadata": {"method": <backend>, ...}, "mouthCues": [{"start", "end", "value"}]}`; values are Rhubarb shapes `A`-`H`, `X`; open shapes `B C D E F G H` (verifier `OPEN_SHAPES`), `A` closed-lip neutral in the cue check (A5). |
| Timeline | `window.__timelines[<composition id>]`: a GSAP timeline that seeking with `totalTime(t)` renders deterministically; children with `data.type == "character-sequence"`, `data.character` (rig id), `data.rig` (the rig object), `data.steps[{name, start, duration, off, speech, sound, cues}]` (`speakCues` steps carry the line's own cue data). |
| Rig object | `rig.host` (element with an `id`, the cast member's host), `rig.svg`, `rig.el.khuon` (face), `rig.el.momG` (mouth group: its origin follows the head, not the drawn shape), `rig.el.batL/batR` (arm groups incl. forearm + hand), `rig.el.chanL/chanR` (leg groups), `rig.s` numeric state: `mieng` (mouth open 0..1) and the pose channels (`batX cangX vungX duiX ongX nhacX`, head/torso channels). |
| Registry | `window.VGCharacter.createCharacter(host, {id})` / `createPet(host, {species})` (the verifier wraps them to see idle cast members, A8). |

Verifier dependencies on these names: `aethercartoon/probe.js`, `probe_registry.js`, `avvisual.py` (`LIMB_CHANNELS`,
`OPEN_SHAPES`, `IGNORE_CHANNELS = {"mieng"}`), `expect.py`, `verify._check_cues`.

## 3. Character definitions (library)

`library/characters.json`: per cast name `rig` or `species`, `height`, `voice` (Kokoro voice id), `speed`, `lang`
(`en-us`/`en-gb`), `narrator`, `description`, `wears`. Identity is defined here once (INV-06): a screenplay cannot
override rig or voice; the verifier's `continuity` check requires the same rig per cast member in every scene.

## 4. Determinism and provenance the engine relies on

- Same `scene.json` + same checkout + same backend -> same composition (the compile cache key includes the
  fingerprint of the compiler, runtime bundle, action catalog, vendor and configs: `provenance.py`).
- The timeline must be deterministic under seeking (renders are frame-parallel).
- The runtime bundle digest must be identical across the scenes of one film (continuity check).

## 5. Compatibility tests a successor must pass

| Level | Test |
|---|---|
| Unit (no engine) | `tests/test_continuity_registry.py`, `tests/test_av_acceptance.py` (probe/visual contracts on synthetic data), `tests/test_lipsync.py` (cue backends), `tests/test_reference_suite.py` |
| Real engine | `AETHER_INTEGRATION=1 pytest tests/test_integration.py` (8 real E2E incl. the A4/A5 negative controls and the A8 sound-effects film) |
| Differential oracle | produce each fixture of `tests/fixtures/reference/SUITE.json`, then `python scripts/reference_suite.py check <id> <generation>`: the contract fields must match exactly; timing differences are listed and must be explained |
| Negative controls | `docs/campaign-a/evidence/A4-calibrate.py` (166 controls: 164 must fail their intended checks, 2 N/A) and `A9-motion-limb.py` (frozen negatives must all FAIL) |
