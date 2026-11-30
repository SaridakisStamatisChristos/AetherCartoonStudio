# Architecture

AetherCartoon Studio is a thin, deterministic orchestration layer. It owns the screenplay format, the
persistent cast, speech synthesis, caching, film assembly and verification. Character drawing and
animation, lip-sync cue generation and frame rendering stay in two upstream projects. Those projects
are consumed as **pinned, unmodified external dependencies**, and none of their source is copied into
this repository.

## Data flow

```mermaid
flowchart TD
    SP["screenplay.json<br/>(scenes, placement, script)"] --> V[screenplay.py<br/>validate + expand]
    LIB["library/characters.json<br/>(rig, height, voice per character)"] --> V
    V -->|"one upstream scene.json per scene<br/>(identity from library)"| SPEECH
    SPEECH["tts.py — Kokoro ONNX, CPU<br/>cache/speech/&lt;hash&gt;.wav"] -->|"turn.audio = voice/&lt;who&gt;-&lt;hash&gt;.wav"| COMPILE
    COMPILE["character-skill-build<br/>tools/scene.py (pinned commit)"] -->|"index.html + rig bundle + GSAP<br/>+ mouth cues (spectral) + timings.json"| RENDER
    RENDER["HyperFrames CLI (npm, pinned)<br/>headless Chrome capture"] -->|"cache/renders/&lt;hash&gt;.mp4"| NORM
    NORM["FFmpeg normalize<br/>scale to output size, fps, AAC 48 kHz"] -->|"cache/parts/&lt;hash&gt;.mp4"| ASM
    ASM["FFmpeg assemble<br/>xfade + acrossfade / concat"] --> OUT["outputs/&lt;film&gt;/<br/>film.mp4 · film.srt · film.jpg · manifest.json"]
    OUT --> VER["verify.py + expect.py · avaudio.py · avvisual.py · probe.py · srt.py<br/>decode · format · frames · duration · timeline · dialogue · audio_mix<br/>subtitles · sidecars · cues · mouth · motion · continuity · captions"]
    VER --> REP["verify.json + continuity.png"]
```

No step calls an LLM, a paid API or a cloud renderer. Writing a screenplay by hand, or with any
external tool, is the only creative input.

## Repository boundaries

```mermaid
flowchart LR
    subgraph ACS["AetherCartoonStudio (this repo)"]
        E[aethercartoon/ engine]
        L[library/ cast]
        X[examples/ screenplays]
        C[compat/win/ shims]
        K[aether.lock.json pins]
    end
    subgraph EXT["External, pinned, unmodified"]
        CSB["character-skill-build fork<br/>~/character-skill-build @ 59e01db"]
        HFN["hyperframes CLI 0.9.52<br/>(npm cache)"]
        HFS["hyperframes fork source<br/>~/hyperframes @ da8c087 (dev only)"]
        KOK["Kokoro v1.0 ONNX model + voices<br/>models/kokoro (SHA-256 pinned)"]
    end
    E -->|subprocess| CSB
    E -->|node, locked runtime| HFN
    E -->|onnxruntime CPU| KOK
    HFS -. "optional source build" .- HFN
```

| Concern | Owner |
|---|---|
| Screenplay schema, cast continuity, voices | `aethercartoon/screenplay.py`, `library/characters.json` |
| Speech synthesis and caching | `aethercartoon/tts.py` (kokoro-onnx 0.6.1, CPUExecutionProvider) |
| Staging, cache keys, resumability, assembly, SRT | `aethercartoon/pipeline.py` |
| Acceptance checks | `aethercartoon/verify.py` (orchestration, frames, cues), `expect.py` (expected schedule), `avaudio.py` (acoustic oracle), `probe.py` + `probe.js` (DOM probe), `avvisual.py` (mouth, motion, rig identity, captions), `srt.py` |
| SVG/GSAP rig, actions, camera, captions, mouth cues, audio clip timing | character-skill-build `tools/scene.py` |
| Frame-accurate capture and encoding | HyperFrames CLI |
| Windows portability of the upstream tooling | `compat/win/` (no upstream edits) |

## Integration contract with character-skill-build

The engine writes a plain `scene.json` that `tools/scene.py` accepts unchanged:

- `characters[]`: `name`, `id` (rig) or `species`, `height`, plus placement keys (`x`, `enter`,
  `faces`, `seated`, …). The upstream `voice` key is **never** set, because it selects the upstream
  Vietnamese TTS adapter.
- every spoken turn gets `"audio": "voice/<who>-<hash>.wav"`, a Kokoro WAV next to the scene file;
  `scene.py --cues <backend>` then generates `*.cues.js` with the backend resolved by `lipsync.py` (A5: pinned Rhubarb
  for `auto` when installed, else spectral; never upstream's own `auto`),
  places `<audio>` clips and times the conversation in headless Chrome, writing `timings.json`.
- the engine reads `timings.json` (`duration`, `lines[{start,end,text}]`) for subtitles and verification.
- intro/outro cards go only on the first/last scene (same rule as upstream `tools/film.py`).

## Caching and resumability

Keys are full SHA-256 digests of each stage's effective inputs (Campaign A2). Objects are validated before
publication (complete decode, expected streams/size/fps; WAV header, sample count, finite and non-silent)
and re-validated on every hit (byte digest plus recorded metadata). An inconsistent entry is moved to
`cache/quarantine/<stage>/` (never deleted) and only that stage and its descendants are rebuilt.

| Stage | Key includes | Stored at |
|---|---|---|
| speech | text, voice, exact speed, lang, kokoro-onnx/onnxruntime/phonemizer/espeakng versions, model + voices SHA-256 | `cache/speech/<key>.wav` + record `.json` |
| compile | upstream scene.json, **bytes of every referenced image**, speech digests, character-skill-build *content* fingerprint, browser digest, selected lip-sync backend (+ Rhubarb runtime digest when used) | `build/<film>/<scene>/composition/.aether-compile.json` (key + SHA-256 of every file) |
| render | compile key, fps, quality, canvas, HyperFrames CLI version, Node version | `cache/renders/<key>.mp4` + record |
| normalize | render key, output size/fps, FFmpeg version + configuration | `cache/parts/<key>.mp4` + record |
| film | part keys, transition, fps, FFmpeg identity | `outputs/<film>/film.mp4` + `.aether-film.json` (key + SHA-256) |

Temporary files are unique per process and attempt and are renamed into place only after validation.
Rendering uses a disposable copy of the composition, because the renderer writes work files into its
project folder. `--force` reads no cache at any stage, speech included.

**Assets.** Image references (`background.image`, `props[].image`, `props[].items[].image`,
`set.cutouts[].image|screen`, `set.panels[].image`, turn `show.image`, `intro`/`outro` `logo`) are resolved
against the screenplay's folder (or a trusted `--asset-root`). After resolving symlinks and junctions they
must stay inside an allowed root. URLs, reserved device names and non-image types are rejected. Each image
is copied **by value** into the build folder under `assets/<sha16>-<name>`, so the compiler reads exactly
the bytes that were hashed. Audio assets (`music`, `sounds`, explicit turn `audio`) are rejected: the A4
verifier models the film audio as the synthesized dialogue clips only (anything else is "unexpected audio"),
and there is no stem provenance or mix oracle for other sources yet.

**Dependency policy.** By default (strict), character-skill-build must be at the commit pinned in
`aether.lock.json`, with no uncommitted or untracked files in the paths that affect a build. `--dev`
accepts anything, records the actual fingerprints in `manifest.json` and marks the film
`release_qualified: false`. User files and forks are never modified.

## Concurrency, publication and recovery (Campaign A3)

- **Locks.** Every stage (speech, compile, render, normalize, film) takes a per-key OS lock
  (`msvcrt.locking` / `fcntl.flock`) and re-checks the cache once it holds the lock, so concurrent jobs
  build a shared object once. The OS releases the lock of a crashed holder, so stale locks never need to be
  deleted. Waits are bounded (`AETHER_LOCK_WAIT`) and name the holder. A job holds at most one stage lock
  at a time, plus the lock of its own output folder. Locking is guaranteed on local filesystems only.
- **Compositions** are content-addressed (`build/compositions/<key>`), so different inputs never share a
  folder. Rendering uses a disposable copy.
- **Publication.** A film is built in `outputs/<film>/.candidates/<id>/` under the output lock and verified.
  Then the folder is renamed into `generations/<id>/`, and `CURRENT.json` is atomically replaced (temporary
  file + `os.replace`). That pointer write is the commit point; there is no claim of a multi-file atomic
  rename. Previous generations stay intact. Only a verification status of PASS is published. A FAIL or
  an exception goes to `failed/<id>/` (with `error.txt` for exceptions); UNVERIFIED (a required check could not
  be measured, e.g. no Chrome for the DOM probe) and `--no-verify` output go to `unverified/<id>/`. None of
  these ever moves the pointer.
  A crashed job's candidate stays in `.candidates/` for inspection. A generation contains only the sidecars
  that this production made, so a stale `film.srt` or `film.jpg` cannot survive.
- **Portability.** Manifest paths are relative to the generation. Each generation carries its library and
  screenplay snapshots and the whole compiled composition of every scene (`scenes/<id>/`: page, rig runtime,
  cues, timings and the source WAVs), so `aether verify` works on a copy anywhere against the film's own
  sources. CLI verification is read-only. Generations from before A4 (manifest schema < 3) lack the source
  clips and runtime: they re-verify as UNVERIFIED and should be re-produced.
- **Supervision.** Child processes run in their own process group with per-stage timeouts (`TIMEOUTS` ×
  `AETHER_TIMEOUT_SCALE`). On a timeout or interruption the whole tree is killed (`taskkill /T` or
  `killpg`). Output streams to disk; only a bounded tail is kept in memory.
- **Resume.** Rerunning the same command reuses every validated stage, so an interrupted job continues
  from the first missing object.

## Offline mode

Provisioning (online, once) is separate from production; see `docs/PROVISIONING.md`. Production runs the
locked HyperFrames runtime from `tools/hyperframes/` with its provisioned browser and a private, disposable
CLI cache, the pinned FFmpeg from `tools/ffmpeg/`, local Kokoro files and the vendored rig/GSAP: it never
uses `npx` or downloads anything. Every composition is audited for network references right before it is
rendered (`aethercartoon/offline_audit.py`); `--offline` turns a finding into a refusal.

Enforcement is an OS boundary, not environment variables: on Linux the offline qualification runs the
production inside a loopback-only network namespace and proves an intentional DNS/TCP/UDP/HTTPS probe is
blocked there. Windows offline enforcement is unverified (monitoring only). Details and limits:
`docs/OFFLINE.md`.

## Windows compatibility layer (`compat/win/`)

The upstream character tooling assumes a POSIX shell. Rather than patching the fork, the engine
injects three shims into its child processes on Windows only:

1. `sitecustomize.py` (loaded through `PYTHONPATH`): `select.select()` accepts pipes, using
   `PeekNamedPipe` (`tools/chrome_run.py` waits on Chrome's stderr with `select`), and
   `subprocess.Popen` resolves bare program names through `PATHEXT` (`['npx', …]` → `npx.cmd`).
2. `bin/python3`: upstream `sh` scripts call `python3`.
3. `PATH` gets Git for Windows' `bin` (for `sh tools/chrome.sh`) and `CHROME` is set to the discovered
   browser; `PYTHONUTF8=1` fixes the cp1252 console crash on the upstream help text.
