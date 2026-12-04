# Screenplay format (v0.1)

A screenplay is one JSON file (`*.screenplay.json`) describing a whole film. Unknown keys are errors.
Working examples are in `examples/films/`.

```json
{
  "id": "a-day-out",
  "title": "A Day Out",
  "output": { "width": 1920, "height": 1080, "fps": 30, "quality": "looks" },
  "canvas": { "width": 1920, "height": 1080 },
  "transition": { "kind": "fade", "duration": 0.8 },
  "subtitles": true,
  "poster": 3.0,
  "seed": 11,
  "intro": { "title": "A Day Out", "text": "Episode 1" },
  "outro": { "title": "The End" },
  "library": "my-cast.json",
  "scenes": [ { "...": "see below" } ]
}
```

| Key | Default | Meaning |
|---|---|---|
| `id` | file name | Output folder `outputs/<id>/`; lowercase letters, digits, `-` |
| `output.width/height` | 1920×1080 | Final video size; must keep the canvas aspect ratio (FFmpeg scales with Lanczos) |
| `output.fps` | 30 | Render and output frame rate (1–120) |
| `output.quality` | `looks` | HyperFrames quality: `draft` (fast preview), `looks`, `standard`, `high`, `delivery` |
| `output.lipsync` | `auto` | Mouth-cue backend: `auto` (pinned Rhubarb if installed, else `spectral`; recorded), `rhubarb` (fail if missing), `spectral`, `amplitude`. `--lipsync` overrides it. See [LIPSYNC.md](LIPSYNC.md) |
| `canvas` | 1920×1080 | Composition size the rig is laid out on (character `x` positions use it); use 1080×1920 for vertical |
| `transition.kind` | `fade` | `fade`, `dissolve`, `fadeblack`, `slide`, `wipe`, or `cut` (no overlap) |
| `transition.duration` | 0.8 | Overlap in seconds (0–3; ignored for `cut`) |
| `subtitles` | true | Write `film.srt` from every spoken line |
| `poster` | 1.0 | Second of the film saved as `film.jpg`; `false` for none |
| `seed` | — | Base random seed; scene *n* gets `seed + n` unless it sets its own |
| `intro` / `outro` | — | Title cards (`title`, `text`, `cta`, `logo`, `dur`, `color`), kept on the first / last scene |
| `library` | `library/characters.json` | Alternative cast file, relative to the screenplay |

## Scenes

```json
{
  "id": "clinic",
  "background": { "wall": "#1f4a5c", "wallDark": "#0c1c26", "floor": "#0f2a38" },
  "props": [ { "kind": "counter", "x": 250, "color": "#5f7d8c" } ],
  "characters": [
    { "name": "dr_lee", "x": 560, "enter": "left", "faces": "sam" },
    { "name": "sam", "x": 1300, "seated": "chair", "faces": "dr_lee" },
    "bella"
  ],
  "script": [
    { "who": "bella", "do": ["wagTail"] },
    { "who": "dr_lee", "say": "Hello! And this must be Bella.", "mood": "happy", "do": ["wave"] },
    { "who": "sam", "say": "She has been sleepy this week.", "mood": "worried", "shot": "wide" },
    { "together": [ { "who": "dr_lee", "do": ["nod"] }, { "who": "sam", "do": ["cheer"] } ] }
  ],
  "camera": true,
  "captions": true
}
```

- `characters` lists **library names** with per-scene placement only: `x`, `enter`, `faces`, `seated`,
  `holds`, `holdsHidden`, `z`, `on`, `wears`, `side`, `rides`, `inTub`. Identity keys (`id`, `rig`,
  `species`, `height`, `voice`) are rejected here, because they come from the library so that each
  character stays the same across scenes and films.
- `script` turns use the character-skill-build turn keys (`who`, `say`, `do`, `shot`, `mood`, `show`,
  `enter`, `exit`, `view`, `dur`, …). Every `say` without an `audio` gets Kokoro speech in the speaker's
  library voice. A per-line `voice` is rejected.
- Other scene keys pass through to `tools/scene.py` unchanged: `seed`, `gap`, `background`, `props`,
  `camera`, `captions`, `layout`, `music`, `musicVolume`, `set`, `sides`, `marks`, `sounds`, `hook`.
  Their full reference is in character-skill-build (`python tools/scene.py --help`, `references/`).
- Actions in `do` come from the rig (`wave`, `nod`, `cheer`, `greet`, `write`, `bark`, `wagTail`,
  `meow`, `[face, "@name"]`, `[handOver, "@name"]`, …); see `tools/action-catalog.json` upstream.

## Character library (`library/characters.json`)

```json
{ "characters": {
    "mia":      { "rig": "girl", "height": 600, "voice": "af_heart", "speed": 1.0, "lang": "en-us" },
    "bella":    { "species": "dog", "height": 320 },
    "narrator": { "narrator": true, "voice": "bm_george", "lang": "en-gb" }
} }
```

- `rig`: a character id registered in character-skill-build (`barista`, `boy`, `clerk`, `girl`,
  `grandpa`, `granny`, `manager`, `mother`, `owner_man`, `owner_woman`, `pharmacist`,
  `receptionist`, `vet`). `species`: `dog`, `cat`, `orange_cat`, `black_cat`, `white_cat`, `calico`.
- Sound effects (A8): a scene's `"sounds"` table plays a WAV each time a matching action step starts:
  `"sounds": { "wave": "sfx/whoosh.wav", "bella.bark": { "file": "sfx/bark.wav", "volume": 0.8, "at": 0.1 } }`.
  A key is an action name (any character) or `who.action` (one character; wins over the plain action). `volume` is
  linear, 0 < v ≤ 1 (default 1); `at` is a delay in seconds after the step starts, 0–10 (default 0). Files are WAV,
  mono or stereo, at most 30 s, inside the screenplay folder or an `--asset-root`, and are copied by value and
  content-hashed (a changed file rebuilds only its scene). At most 32 sounds per scene. Leave headroom: keep files at
  ≤ −6 dBFS peak (full-scale sounds are limited in the render chain and then fail `audio_mix`).
- Music (`music`, `musicVolume`) and a turn's `audio` file are rejected: the verifier cannot model them. Every
  spoken line is synthesized from `say`.
- A film without any spoken line is valid: dialogue, cue and lip-sync checks are NOT_APPLICABLE and the audio must be silent (apart from declared sound effects).
- `voice`: any Kokoro voice (`.\aether.ps1 voices`); `lang`: `en-us` or `en-gb`; `speed`: 0.5–2.0.
- `narrator: true`: an off-screen voice with captions and no body.

### Native world camera tracks (Campaign C6 ingress)

A scene with `foundryEnvironment` may include `cameraTrack`. Each entry contains
`start`, `duration` (seconds aligned to milliseconds) and `preset` with the exact
pinned world-camera `id` and `digest` from the local ACE catalog. `follow_mark` also
requires a `target` naming a mechanical actor with a sequence; other presets reject
that field. An empty track keeps the static camera. No arbitrary transform, code,
URL or lens field is accepted. The native compiler rechecks the digest and camera
bounds; passing input validation is not proof of good framing.

At most 32 entries are allowed, with duration 0.15–40 seconds each, sorted without
overlap and ending by 120 seconds. Legacy camera options cannot be combined with
a native world. Old films without this optional field are unchanged. See
[the C6 contract](campaign-c/C6-SHOTS.md) for admitted profiles and remaining
shot-planning/actual-media qualification; this additive ingress is not the complete
C6 director or a claim of artistic quality.


A sequential flat turn may also use the native literal `"shot": false` to hold
the camera. Boolean true, numeric values and null are rejected. The new C6
`project shots flat-plan` command emits a separate draft from explicit shot
intent and exact source/library digests. Sequential flat Foundry turns now use a
Studio bridge to the pinned native browser SDK. Only camera hints/options are
withheld from the native parser, then restored before its `conversation` call;
dialogue, actions, identities and measured timing remain native. Parallel turns,
partner expansion and alternate layouts fail closed in this bridge.

Bounded flat scene camera options are `kind` (face/chest/full), `duration` (0–1.5 s),
`lead` (0–0.6 s), `wide` (Boolean), `fill` (0.2–0.82), and `centerY` (0.2–0.5).
The SDK represents duration zero as a 1 ms native cut. Existing default easing and
automatic wide returns remain observable behavior. No arbitrary transform or
tracking callback is admitted. `project shots flat-visibility` binds a separate
explicit visibility policy to the actual compiled composition. Existing `check`
and `preview` commands check geometry and decoded film/raster contribution. See
the C6 contract for exact limits and the separate human editorial gate.
