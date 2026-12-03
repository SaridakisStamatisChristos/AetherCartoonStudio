# AetherCartoon Studio

**A local, LLM-free cartoon production engine (v0.1).** You write a screenplay JSON and get back a
verified, lip-synced, multi-character, multi-scene film (`film.mp4` + `film.srt` + poster). Everything
runs on your machine's CPU: Kokoro ONNX speech, SVG/GSAP character animation, headless-Chrome
rendering and FFmpeg assembly. There are no paid APIs, no cloud rendering, and no model calls per
frame or per line.

```
screenplay.json ──► Kokoro TTS (CPU) ──► character-skill-build scene compiler ──► HyperFrames CLI ──► FFmpeg ──► film.mp4 + .srt
      ▲                 cached by hash          rig · mouth cues · camera · captions     cached renders     transitions      + verify.json
library/characters.json (persistent cast: rig + voice per character)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for diagrams and the integration contract.

## Quick start (Windows 10/11)

```powershell
git clone https://github.com/SaridakisStamatisChristos/AetherCartoonStudio.git
cd AetherCartoonStudio
powershell -ExecutionPolicy Bypass -File .\install.ps1        # one-time, ~400 MB of downloads
.\aether.ps1 produce examples\films\a-day-out.screenplay.json
```

The film is published as an immutable *generation*: `outputs-day-out\CURRENT.json` points to
`generations\<id>\`, which holds `film.mp4`, `film.srt`, `film.jpg`, `manifest.json`, `verify.json`,
`continuity.png` and the cast and screenplay snapshots. A film is published only after verification passes.
Failed or `--no-verify` results go to `failed\` or `unverified\` and never replace the published film.
`.ether.ps1 status outputs-day-out` shows what is current.

**Prerequisites** (the installer checks them): Node.js 22+, Python 3.11, Git for Windows, Google
Chrome and winget. The installer adds FFmpeg with winget if it is missing. Expect about 1 minute of
render time per 15 seconds of 1080p film on a typical laptop CPU.

## Commands

| Command | What it does |
|---|---|
| `.\aether.ps1 produce FILE.screenplay.json` | Full pipeline + automatic verification (exit 0 = all checks pass) |
| `… produce FILE --width 1280 --height 720 --fps 24 --quality draft` | Override resolution, FPS and render quality |
| `… produce FILE --dry-run` | Speech + compile only (fast check of a new screenplay) |
| `… produce FILE --offline` | No network: npm cache only, proxies blocked, compositions audited |
| `… produce FILE --force` | Read no cache at any stage (speech included); publish fresh validated results |
| `… produce FILE --dev` | Allow an unpinned/dirty character-skill-build (film marked not release-qualified) |
| `… produce FILE --asset-root DIR` | Trust an extra folder for screenplay images (repeatable) |
| `.\aether.ps1 batch examples\films` | Produce every `*.screenplay.json` in a folder; failures don't stop the batch |
| `.\aether.ps1 verify outputs\a-day-out` | Re-run the acceptance checks |
| `.\aether.ps1 tts --text "Hi!" --voice af_heart --out hi.wav` | One line of speech |
| `.\aether.ps1 voices` / `cast` / `doctor` | List voices / the character library / check the install |

`produce` exits 2 when verification fails or a required check remains UNVERIFIED. `batch` reports either
case as a failed item and exits 1. Explicit `--no-verify` and `--dry-run` requests can exit 0 without a
verified film; `--no-verify` results remain under `unverified/` and never replace `CURRENT.json`.

`aether.ps1` is a thin wrapper around `python -m aethercartoon`, which works on any OS where the
dependencies exist.

## Writing a film

- **Screenplay**: scenes, who stands where, and who says or does what. Reference: [docs/SCREENPLAY.md](docs/SCREENPLAY.md).
- **Cast**: [library/characters.json](library/characters.json). Each character's rig, height and voice
  are defined once. Screenplays can't override them, so a character looks and sounds the same in every
  scene and every film.
- **Examples**: [examples/films/a-day-out.screenplay.json](examples/films/a-day-out.screenplay.json)
  is two scenes with 6 characters, a narrator and a recurring character, with fade transition,
  captions and camera cuts. [examples/films/hello.screenplay.json](examples/films/hello.screenplay.json)
  is a 720p draft smoke test. [examples/bench/longform-a8-1min.screenplay.json](examples/bench/longform-a8-1min.screenplay.json)
  adds per-action sound effects (`"sounds"`, verified by the `sfx` check).

## Caching, resume and batch

Every stage is content-addressed: speech per line, compiled scene, render per scene, normalized
part, final film. Rerunning a command after an interruption, or after editing one line, redoes only
what changed. An edited line means one new WAV and one scene re-render; a different resolution means
re-scaling only. Caches live in `cache/` and are shared by all films. Delete the folder to reclaim
space. Details: [docs/ARCHITECTURE.md#caching-and-resumability](docs/ARCHITECTURE.md#caching-and-resumability).

Rendering dominates production time and is limited by free RAM: the number of capture browsers follows the memory
available when each scene starts, so closing other applications speeds a production up. Time, memory and disk
figures, the worker rule and the tuning variables: [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

## Verification

`produce` ends with automatic checks, written to the generation's `verify.json`. Each check is PASS,
FAIL, UNVERIFIED (could not be measured) or NOT_APPLICABLE, and only a PASS film is published.
Expectations come from the screenplay, the compiled scenes and the source recordings, never from the
rendered output: exact frame count and timing · each line's own recording at its time in the film audio
(cross-correlation) and nothing else in it · SRT text, start and end · mouth cues bound to their line ·
the rendered mouth following the rig while each visible character speaks · characters moving where the
scene moves them · each declared sound effect at its action's time · the same rig per character in every
scene. Details and thresholds:
[docs/VERIFICATION.md](docs/VERIFICATION.md).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q                          # unit tests (seconds; no models needed)
$env:AETHER_INTEGRATION = '1'; .\.venv\Scripts\python.exe -m pytest tests\test_integration.py -q   # real end-to-end render
```

## Dependencies and pins

All versions are pinned in [aether.lock.json](aether.lock.json) and [requirements.txt](requirements.txt):
HyperFrames CLI `0.9.52`, character-skill-build commit `1187f6e3` (Campaign B integration candidate), HyperFrames source commit
`da8c087c` (optional, development only), kokoro-onnx `0.6.1`, and the Kokoro v1.0 model and voices by
SHA-256. The two upstream projects stay **independent external checkouts** (default
`%USERPROFILE%\character-skill-build`, override with `AETHER_CHAR_ROOT`). This repository contains
none of their source, and the engine never modifies them. Licenses:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Model weights, virtual environments, caches and
videos are never committed.

## Status and limits

- English speech only (`en-us`, `en-gb`). Other languages need a separately verified model.
- Lip sync: without extra tools the compiler's spectral cue analysis is used (approximate, not phoneme-exact).
  `aether install-rhubarb` provisions the pinned [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync)
  (checksum-verified, optional); `--lipsync auto|rhubarb|spectral|amplitude` selects the backend and the manifest
  records which one was used. See [docs/LIPSYNC.md](docs/LIPSYNC.md).
- Characters are limited to the rigs registered in character-skill-build.
- The character-skill-build studio UI is Vietnamese. An English studio and GUI are future work;
  v0.1 is the CLI engine.
- `--offline` blocks npm and proxy-honouring clients and audits compositions for remote assets. Offline production
  is **enforced and certified on Linux x86-64 only** (network namespace); on Windows it is not enforced and not
  certified (see [docs/OFFLINE.md](docs/OFFLINE.md)).
- Platforms: Windows 10/11 x64 and Linux x86-64 (both in CI). macOS and ARM are unsupported.
- Films are qualified on fixtures of up to about 1 minute; no claim is made for longer films.
- Screenplays, libraries and assets are trusted local input (they become a composition the headless browser runs).
  Security and privacy model: [docs/SECURITY.md](docs/SECURITY.md).
- Optional future layers: LLM-assisted screenplay drafting, which would emit the same validated JSON.
  The engine itself never needs it.
