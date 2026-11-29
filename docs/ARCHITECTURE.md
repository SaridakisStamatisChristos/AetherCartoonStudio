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
    OUT --> VER["verify.py<br/>decode · format · duration · speech · silence<br/>subtitles · lipsync · animation · continuity"]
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
    E -->|npx| HFN
    E -->|onnxruntime CPU| KOK
    HFS -. "optional source build" .- HFN
```

| Concern | Owner |
|---|---|
| Screenplay schema, cast continuity, voices | `aethercartoon/screenplay.py`, `library/characters.json` |
| Speech synthesis and caching | `aethercartoon/tts.py` (kokoro-onnx 0.6.1, CPUExecutionProvider) |
| Staging, cache keys, resumability, assembly, SRT | `aethercartoon/pipeline.py` |
| Acceptance checks | `aethercartoon/verify.py` |
| SVG/GSAP rig, actions, camera, captions, mouth cues, audio clip timing | character-skill-build `tools/scene.py` |
| Frame-accurate capture and encoding | HyperFrames CLI |
| Windows portability of the upstream tooling | `compat/win/` (no upstream edits) |

## Integration contract with character-skill-build

The engine writes a plain `scene.json` that `tools/scene.py` accepts unchanged:

- `characters[]`: `name`, `id` (rig) or `species`, `height`, plus placement keys (`x`, `enter`,
  `faces`, `seated`, …). The upstream `voice` key is **never** set, because it selects the upstream
  Vietnamese TTS adapter.
- every spoken turn gets `"audio": "voice/<who>-<hash>.wav"`, a Kokoro WAV next to the scene file;
  `scene.py` then generates `*.cues.js` (spectral analysis; Rhubarb is used automatically if installed),
  places `<audio>` clips and times the conversation in headless Chrome, writing `timings.json`.
- the engine reads `timings.json` (`duration`, `lines[{start,end,text}]`) for subtitles and verification.
- intro/outro cards go only on the first/last scene (same rule as upstream `tools/film.py`).

## Caching and resumability

| Stage | Key (SHA-256 of) | Stored at |
|---|---|---|
| speech | text, voice, speed, lang, model+voices file hashes | `cache/speech/<key>.wav` + `.json` |
| compile | upstream scene.json (incl. speech keys), character-skill-build commit, engine version | `build/<film>/<scene>/composition/.aether-compile.json` |
| render | compile key, fps, quality, HyperFrames version, canvas | `cache/renders/<key>.mp4` |
| normalize | render key, output width/height/fps | `cache/parts/<key>.mp4` |
| film | part keys, transition | `outputs/<film>/.aether-film.json` |

Renders and parts are written as `*.partial.mp4` and renamed only once ffprobe can read them. An
interrupted run therefore resumes at the first unfinished scene. Changing one line of dialogue
re-synthesizes one WAV and re-renders one scene. Changing only the output resolution re-runs only
normalization and assembly. Because cache keys are content hashes, the cache is shared between films:
two films that share a scene render it once.

## Offline mode

After `install.ps1` has run once online, `--offline`:

- sets `npm_config_offline=true`, so `npx` resolves `hyperframes@0.9.52` from the npm cache or fails;
- points `HTTP(S)_PROXY` at a closed local port (`127.0.0.1:9`), with `NO_PROXY` for loopback, so any
  proxy-honouring client in the child processes fails fast instead of reaching the network;
- audits each compiled `index.html` and refuses compositions that reference `http(s)://` assets.

Kokoro, the rig bundle, GSAP (vendored by character-skill-build) and FFmpeg are local files. Headless
Chrome does not honour proxy environment variables, so this mode cannot claim browser-level network
isolation. The audit covers what a composition loads, and `docs/VERIFICATION.md` records exactly what
was verified.

## Windows compatibility layer (`compat/win/`)

The upstream character tooling assumes a POSIX shell. Rather than patching the fork, the engine
injects three shims into its child processes on Windows only:

1. `sitecustomize.py` (loaded through `PYTHONPATH`): `select.select()` accepts pipes, using
   `PeekNamedPipe` (`tools/chrome_run.py` waits on Chrome's stderr with `select`), and
   `subprocess.Popen` resolves bare program names through `PATHEXT` (`['npx', …]` → `npx.cmd`).
2. `bin/python3`: upstream `sh` scripts call `python3`.
3. `PATH` gets Git for Windows' `bin` (for `sh tools/chrome.sh`) and `CHROME` is set to the discovered
   browser; `PYTHONUTF8=1` fixes the cp1252 console crash on the upstream help text.
