# Third-party notices

AetherCartoon Studio's own code (`aethercartoon/`, `compat/`, `scripts/`, `tests/`, `install.ps1`,
`aether.ps1`) is MIT-licensed (see `LICENSE`). **This repository redistributes none of the components
below.** `install.ps1` fetches each one from its official source onto the user's machine, and each
remains under its own license. Review these terms before distributing rendered films commercially or
bundling any component.

| Component | Version / pin | License | How it is used |
|---|---|---|---|
| character-skill-build (fork of tinhthanh/character-skill-build) | commit `59e01db2` | MIT | External checkout; scene compiler, SVG/GSAP rig, mouth cues. Not modified. |
| GSAP (vendored inside character-skill-build) | 3.15.1 | GreenSock Standard License (https://gsap.com/standard-license) | Runs inside each composition. Its terms apply to any redistribution of compositions or an editor that embeds it. |
| HyperFrames CLI (`hyperframes` on npm, heygen-com/hyperframes) | 0.9.52 | Apache-2.0 | Local headless-Chrome frame capture and encoding via `npx`. No cloud service, account or telemetry (`HYPERFRAMES_NO_TELEMETRY=1`). |
| HyperFrames source fork | commit `da8c087c` | Apache-2.0 | Optional development checkout (`install.ps1 -WithHyperFramesSource`). |
| kokoro-onnx | 0.6.1 | MIT | ONNX inference wrapper for Kokoro TTS. |
| Kokoro-82M v1.0 model + voices (hexgrad/Kokoro-82M, ONNX export from thewh1teagle/kokoro-onnx release `model-files-v1.1`) | SHA-256 in `aether.lock.json` | Apache-2.0 | Speech synthesis. Downloaded to `models/kokoro/`, never committed. |
| onnxruntime | 1.32.0 | MIT | CPU inference (`CPUExecutionProvider`). |
| phonemizer | 3.6.0 | **GPL-3.0** | Text-to-phoneme step of kokoro-onnx (imported at runtime, not redistributed). |
| espeak-ng (shipped in `espeakng-loader` 0.2.4 wheel) | — | **GPL-3.0** | Phonemization backend loaded by phonemizer (not redistributed). |
| soundfile | 0.14.0 | BSD-3-Clause | WAV I/O. |
| numpy | 2.4.6 | BSD-3-Clause (and bundled permissive licenses) | Audio arrays. |
| FFmpeg (Gyan.FFmpeg "full" build via winget) | 9.1 | GPL-3.0 (full build) | Normalization, transitions, assembly, probing. Invoked as an external program. |
| Rhubarb Lip Sync (DanielSWolf/rhubarb-lip-sync), optional | 1.14.0, archive and runtime SHA-256 in `aether.lock.json` | MIT; bundles Boost (BSL-1.0), CMU PocketSphinx / sphinxbase and the US-English acoustic model (BSD-2-style), Flite (BSD-like), fmt / GSL / TCLAP / Sound Change Applier (MIT/BSD). Full texts: `LICENSE.md` in the archive, kept next to the executable | Phoneme-based mouth cues, run by character-skill-build `tools/cues.py`. Provisioned only by `aether install-rhubarb` into `tools/rhubarb/` (git-ignored), never during production. |
| Google Chrome | installed by the user | Google Chrome Terms of Service | Headless rendering engine for scene timing and HyperFrames capture. |

**Using vs. distributing the GPL components.** phonemizer, espeak-ng and the full FFmpeg build are
GPL-3.0. Using them locally to make films puts no obligation on the films. If you ever ship a bundled
installer or binary that *includes* these components, the GPL then applies to that distribution.

**Fonts, music and assets.** The example screenplays use only the rigs, props and backgrounds shipped
with character-skill-build. Any music or images you add need their own suitable license.
