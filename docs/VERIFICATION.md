# Verification report — v0.1 (2026-11-29)

Reference machine: Windows 11, AMD Ryzen 9 7845HX, 15 GB RAM, CPU only
(`reports/environment.json`). Every result below comes from real commands on that machine. The
machine-readable evidence is in `reports/reference-run/`.

## Acceptance gates

| Gate | Result | Evidence |
|---|---|---|
| Environment | **PASS** | Node 22.17.0, Python 3.11.9, Git 2.53, FFmpeg/ffprobe 9.1 (installed via winget), Bun 1.4.5, Chrome 158 |
| Fork setup | **PASS** | character-skill-build: `origin` = SaridakisStamatisChristos fork, `upstream` = tinhthanh, `main` @ `59e01db2`. hyperframes: `origin` = fork, `upstream` = heygen-com, `main` @ `da8c087c`. Both clean. |
| Free published CLI | **PASS** | `npx hyperframes@0.9.52 render` of `examples/hyperframes` (17 s, 1920×1080, 30 fps, 510 frames, 3,345,102 bytes, 72 s wall). `lint` reports 1 known error (`../../vendor` path traversal) that does not block rendering; frames show the rig walking and gesturing (`docs/images/phase-c-first-cartoon.png`). |
| MP4 validation | **PASS** | ffprobe metadata, full `ffmpeg -xerror` decode, frames sampled at four times |
| Character studio | **PASS** | `python tools/serve.py` → http://127.0.0.1:8300/studio/ (HTTP 200; `dist/character.slim.js` 200). The studio page itself loads GSAP from cdnjs. Generated compositions do not. |
| Scene compiler | **PASS** | `tools/scene.py examples/scene/scene.json` → index.html, character bundle, GSAP, cues, `timings.json`; rendered 20.3 s with audio. Needed the Windows shims (`compat/win/`). |
| Kokoro CPU TTS | **PASS** | kokoro-onnx 0.6.1, onnxruntime 1.32.0, `CPUExecutionProvider`, model and voices SHA-256 pinned. Voices used: af_heart, am_puck, bf_emma (en-gb), af_bella, am_michael, bm_george (en-gb). About 3.5–6× faster than real time. Silent or empty output is rejected. |
| Dialogue / audio | **PASS** | Cafe conversation (6 lines, 2 voices): each line's RMS in the rendered MP4 matches its source WAV (−20 / −25 dBFS) and gaps are digital silence. The mouth strip (`docs/images/lipsync-mouth-strip.png`) shows open shapes on speech and closed X/A on pauses. Captions match `timings.json`. |
| Multi-scene film | **PASS** | Upstream `tools/film.py` baseline: 72.2 s, fade, SRT, poster. Engine `a-day-out`: 69.8 s = 38.3 + 32.3 − 0.8 transition; 1920×1080, 30 fps, 2094 frames, AAC 48 kHz; 13 SRT entries; all 9 automated checks pass. |
| Repeatable local execution | **PASS** | `install.ps1` (idempotent; fresh-clone path tested in a temp folder) and `aether.ps1 produce …`; `requirements.txt` and `aether.lock.json` pins |
| Source fork build | **PASS with upstream test failures** | `bun install --frozen-lockfile` (724 packages, 70 s), `bun run build` exit 0 (121 s). Tests: core 7531 pass / 5 fail; engine 3663 pass / 31 fail (see below). `bun run dev` → http://127.0.0.1:5190/ "HyperFrames Studio" (HTTP 200). The local fork CLI (0.9.106) rendered `hello`: 9.0 s, decodes, with audio. |
| Offline operation | **PASS (verified at the process level)** | See below |
| Git safety | **PASS** | Both forks clean, with no commits or pushes to them. The only remote change in this work is this repository. |

## Engine checks (`aethercartoon verify`)

Reference run `a-day-out` (`reports/reference-run/a-day-out.verify.json`):

| Check | Result |
|---|---|
| decode | full decode, no errors |
| format | 1920×1080, 30.0 fps, 2094 frames, AAC 48 kHz stereo, 10.7 MB |
| duration | 69.8 s actual = 69.8 s expected |
| speech | 13/13 subtitle windows carry speech (−20 to −27 dBFS); last line ends before the film does |
| silence | every pause between lines is −120 dBFS (digital silence) |
| subtitles | 13 SRT entries = 13 lines, same order, text and start times |
| lipsync | 13/13 lines: spectral cues, 41–68 % open shapes, every line ends closed, cue length = WAV length |
| animation | frame differences inside each scene: cafe 38.6 / 3.9, clinic 25.1 / 28.0 (mean abs. grey level) |
| continuity | Mia: rig `girl`, voice `af_heart` in both scenes; rig present in both compositions; every line in the library voice. Visual: `docs/images/a-day-out-contact.png`. |

![a-day-out frames](images/a-day-out-contact.png)

## Caching, resume and batch

- Second `produce` of an unchanged screenplay: every stage cached, film reused (3.9 s, verification included).
- **Resume:** a draft 1280×720 production was killed while scene 2 was rendering. On rerun, scene 1
  reported `render cached`, only scene 2 rendered, and the result passed all checks.
- **Config change:** `--width/--height/--quality` produce new render or normalize keys only for the
  stages they affect.
- `aether batch examples/films`: 2/2 OK.
- `pytest`: 39 passed, including `test_integration.py` (end to end, with the warm-cache reuse assertion).

## Offline mode

1. **Composition audit:** compiled `index.html` files reference no `http(s)://` assets. GSAP and the
   rig are bundled next to each composition.
2. **Process-level probe** (`scripts/offline_probe.ps1`): runs `produce --offline --force` and
   records every TCP connection of the job's descendant process tree (`node`, `chrome-headless-shell`,
   `python`, `ffmpeg`, …). Result: 32 connections, **all loopback**, and the film passed all checks
   (`reports/reference-run/offline-probe.json`).
3. **System Chrome used for scene timing:** measured on its own for 25 s. A bare headless Chrome
   opened 10 external connections (Google services and a LAN Chromecast probe to a device at
   192.168.1.7:8009). With the engine's injected flags it opened **0**. The engine now always
   disables Chrome background networking, and adds a dead proxy under `--offline`.
4. `npm_config_offline=true` makes `npx` use only the npm cache, which `install.ps1` warms.

Not verified: a run with the machine's network adapter physically disconnected. The checks above
watch the pipeline's own processes rather than cutting the network globally.

## HyperFrames source tests on Windows

All failures fall into Windows-environment categories, and no upstream code was changed:

- `EPERM: operation not permitted, symlink` (symlink security tests): Windows needs Developer Mode
  or admin rights to create symlinks.
- `spawn sleep ENOENT` (processTracker tests): the tests spawn a POSIX `sleep` binary.
- Timeouts: the tests ran at the same time as two 1080p renders.

Full logs are kept locally in `reports/logs/` (git-ignored).

## Windows issues found in the upstream character tooling (worked around, not patched)

See `compat/win/README.md`: cp1252 console encoding, `sh tools/chrome.sh`, `select()` on pipes in
`chrome_run.py`, `subprocess(['npx'])` in `film.py`, and `python3` in `.sh` scripts.

## Known limits

- Spectral lip-sync is approximate. Rhubarb on `PATH` gives phoneme-driven cues automatically.
- English only. The mouth shapes were checked by viewing them; the speech itself was checked only by
  levels, durations and waveform analysis, with no automatic speech recognition.
- Rendering takes about 2.5 min per 35 s scene at 1080p `looks` quality on this CPU, and about
  40 s for a 9 s 720p draft.
