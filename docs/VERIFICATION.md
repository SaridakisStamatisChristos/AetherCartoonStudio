# Verification

## Current acceptance checks (Campaign A4, cue backend record A5)

`produce` and `aether verify` run these checks on every generation. Each check reports a **status**
(PASS, FAIL, UNVERIFIED = could not be measured, NOT_APPLICABLE = nothing to check) with its scope and
measurements. A film is PASS only if no check FAILs and none is UNVERIFIED. Only a PASS film is published.
FAIL goes to `failed/`, UNVERIFIED goes to `unverified/`, and `aether verify` exits 2 for anything but PASS.

**Oracle.** Expectations are built before the rendered film is examined, from inputs the renderer does not
control (`aethercartoon/expect.py`):

- the generation's screenplay, re-validated against its library snapshot with the recorded CLI overrides;
- each scene's compiled composition (authored `data-duration` and the `<audio>` clip schedule);
- the compiler's `timings.json`;
- the source WAVs, including their sample counts, SHA-256 and speech keys recomputed from the line's
  text, voice, speed, language and the recorded TTS identity.

Rendered part durations are never used as expectations. Frame counts use exact decimal arithmetic:
scene frames = ⌈D·fps⌉, blend frames = transition·fps, film frames = ΣNᵢ − (n−1)·B.

Audio correspondence uses the production 48 kHz clock, rounding authored clip
positions to that sample grid. Downsampling clips independently to 16 kHz before
placing them introduced fractional-sample phase errors at 24 fps scene boundaries
(one frame is 2,000 samples at 48 kHz and 666⅔ at 16 kHz). The native-clock oracle
avoids that measurement error without fitting positions to observed audio or
changing the 0–5 kHz band, residual, correlation, lag or gain thresholds. Audio
processing still uses fixed-size windows and a bounded decoded-clip cache.

| Check | What it measures | PASS needs | N/A when |
|---|---|---|---|
| decode | full video and audio decode (`-xerror`) | no error | — |
| format | size, header fps, an audio stream | as requested | — |
| frames | decoded frame count and every frame timestamp (`framemd5`), independent of the header rate | count exact (±1 only for a non-integral blend), uniform 1/fps steps from 0 | — |
| duration | container and audio stream duration | within 1 frame; audio within 50 ms | — |
| timeline | screenplay ↔ compiled schedule ↔ WAVs: count, text, speaker, library voice, speech-key binding, clip start/length, scene durations, no `<audio>` that is neither a line nor a sound effect | no disagreement | — |
| dialogue | per line: NCC of the film audio with the expected track (source clips mixed at the compiled schedule, linear crossfade over blends), lag search ±250 ms | NCC ≥ 0.90, offset ≤ 20 ms, audible (> −45 dBFS), gain within 3 dB of the film's dialogue gain | no spoken line |
| audio_mix | residual film − gain·expected (dialogue + sound effects × volume, A8) on 0–5 kHz (both filtered identically; A5: the render chain attenuates 5–8 kHz by a content-dependent amount), 250 ms windows | ≤ max(−50 dBFS, local expected level − 25 dB) everywhere; nothing after the end | — (a film without dialogue or sound effects must be silent) |
| subtitles | strict SRT parse: count, numbering, order, text (line breaks significant), start **and** end, bounds | times within 1.5 ms | subtitles disabled (then `film.srt` must not exist) |
| sidecars | `film.srt` / `film.jpg` exist exactly when this production made them | — | — |
| cues | per line: structure (contiguous, finite, known shapes, starts at 0, ends closed, length = WAV), bound to the line's WAV and text, φ correlation of open shapes with voiced 10 ms frames; no cue files that belong to no line; (A5, schema ≥ 4) every cue file's backend label = the manifest's selected backend, and the record agrees with the screenplay's requested backend, `phoneme_based`, the fallback reason and the Rhubarb identity | φ ≥ 0.45, and no displacement beyond ±150 ms fits better by > 0.05 | narrator lines without cues |
| mouth | per visible spoken line: mouth ROI anchored on the rig's mouth-group origin from the DOM probe (A8; follows head leans and camera pan/zoom, not the mouth shape), resampled to one size; v(t) = difference from the nearest closed-mouth frame at the same camera scale (face width within 10 %; frames of a fast push without one are left out; A5) (±2 px alignment) against the rig's mouth channel; closed-mouth frames = the lowest-opening quarter that is also within 0.1 of the line's minimum opening (A8); the line's `speakCues` step must play this line's cues | r ≥ 0.8, open−closed contrast ≥ 5 grey levels, mouth channel moves (spread ≥ 0.15) | narrator; speaker not visible (UNVERIFIED if the ROI is < 10 px or < 8 frames are measurable) |
| motion | per visible rig and scene: rendered body crops (3×3 blur, best shift ±6 px at 96 px height, so a pan over a frozen frame is compensated) on every 0.5 s sample pair where the DOM pose changes by ≥ 10; A9: when one limb's own channels (arm: upper arm, forearm, swing; leg: thigh, shin, knee lift) change by ≥ 10, the same measurement also runs on that limb's probed box and the pair counts the larger change (a thin arm swing is not diluted over the whole body) | largest change ≥ 2.1, and mean ≥ 1.9 grey levels or rank correlation of rendered with pose change ≥ 0.7 over ≥ 8 pairs (A5; A4 was peak ≥ 2.4 and mean ≥ 1.9) | the rig's pose never changes by ≥ 10 (static shot) |
| continuity | DOM rig identity per cast member and scene (host element → registered rig; A8: also rigs without action steps, from a registry of the characters the composition creates) and one runtime bundle digest across scenes; voices are bound by `timeline` | as in the library | — |
| captions | burned-in captions: DOM caption visible at each line's midpoint, with words from a line spoken then | — | no scene burns in captions |
| sfx | A8 per-action sound effects: every compiled `sound-N` clip plays the bytes of a declared sound (manifest digest per screenplay key) at its declared volume for the WAV's length; the DOM probe's runtime action steps (not `off`) give exactly one clip per matching step at step start + `at` (`who.action` wins over `action`); each clip is in the film: the film minus everything else (× film gain) matches clip × volume on 0–5 kHz | binding exact; schedule one-to-one within ±6 ms; NCC ≥ 0.90, offset ≤ 20 ms, level within 3 dB, audible | no sounds declared and no sound clips |

**DOM probe** (`probe.py`, `probe.js`): headless Chrome opens a disposable copy of each scene's composition
with a private profile, background networking off and a dead proxy. It seeks the composition's own GSAP
timeline to the sampled frame times (as the renderer does) and reads each rig's face, mouth and body boxes,
mouth channel and pose channels. It tells the verifier what the composition intends; the pixels are
compared against that. Without Chrome the visual checks are UNVERIFIED, so the film is not published.

**What these checks do not claim:**

- Acoustic matching shows that the film carries *these recordings at these times*. It does not show that the
  words are intelligible or correct, because there is no speech recognition (ASR).
- The cue/audio φ test is coarse. It rejects cues displaced in time or made from audio with a different
  rhythm, but it cannot tell apart two short utterances with similar envelopes. The binding check (sound
  file, text, length) is what ties cues to their line.
- The mouth check measures that the rendered mouth region changes when and only when the rig's mouth opens.
  It is not a phoneme-accuracy or perceptual lip-sync score. A5 added a choice of backend (Rhubarb phonemes or
  spectral, see [LIPSYNC.md](LIPSYNC.md)). A5 changed three oracle details on labelled evidence (cue φ leaves closed-lip A out; mouth reference at the same camera scale; motion peak 2.1 with a rank-correlation alternative to the mean), disclosed in the A5 evidence.
- The cue backend label is written by the cue generator. The verifier checks that it is consistent with the
  production record; it cannot prove from the cue file alone that Rhubarb really ran.
- Caption legibility in pixels is not measured.
- `audio_mix` looks at 0–5 kHz. Audio added only above 5 kHz (a pure high whistle) is not detected by it.
- Kokoro speech is not bit-identical between processes on the CPU (NEW-A5-06): films of the same screenplay differ
  byte-wise between runs, and every check compares the film with the clips it was actually made from.
- Music and per-turn audio files are rejected by the screenplay layer. Sound effects (scene `sounds`, A8) are modelled
  as linear-gain stems (HyperFrames `data-volume` → FFmpeg `volume=`, `amix` normalisation compensated). Sounds at or
  near full scale, or mixes that sum above it, are limited again in the render chain; the verifier then reports
  `audio_mix` (correctly: the film differs from the authored mix). Keep sound files at ≤ −6 dBFS peak.
- The pinned rig runtime always idles (breathing, drift), so a fully static authored shot cannot be
  produced. The static-shot ⇒ N/A path is tested with synthetic probe data.
- Generations produced before A4 (manifest schema < 3) lack the source clips and runtime. They verify as
  UNVERIFIED; produce them again.

Calibration, negative controls and holdout results:
[campaign-a/evidence/A4-av-acceptance-20261129.md](campaign-a/evidence/A4-av-acceptance-20261129.md).

---

# Verification report — v0.1 (2026-11-29)

*Historical baseline. Its "Engine checks" table describes the v0.1 verifier, which A4 replaced. The
RMS speech/silence, cue-file-only lip-sync and whole-frame animation checks shown there were shown to accept
counterexamples (AC-07/08/13/16).*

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
