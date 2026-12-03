# Third-party notices

AetherCartoon Studio's own code (`aethercartoon/`, `compat/`, `scripts/`, `tests/`, `install.ps1`,
`aether.ps1`) is MIT-licensed (see `LICENSE`). **This repository redistributes none of the components
below.** `install.ps1` / `scripts/provision-linux.sh` fetch each one from its official source onto the
user's machine (pinned and checksum-verified, see `aether.lock.json`), and each remains under its own
license. Review these terms before distributing rendered films commercially or bundling any component.
The complete generated inventory of the actual dependency graph (all 126 locked npm packages and every
installed Python distribution) is `docs/LICENSES.md` (`scripts/license_inventory.py`).

| Component | Version / pin | License | How it is used |
|---|---|---|---|
| character-skill-build (fork of tinhthanh/character-skill-build) | commit `47a402ba` | MIT | External pinned fork; scene compiler, SVG/GSAP rigs, Foundry and mouth cues. Original copyright and license notices preserved. |
| GSAP (vendored inside character-skill-build) | 3.15.1 | GreenSock Standard License (https://gsap.com/standard-license) | Runs inside each composition. Its terms apply to any redistribution of compositions or an editor that embeds it. |
| HyperFrames CLI (`hyperframes` on npm, heygen-com/hyperframes) | 0.9.52 + 125 transitive packages locked in `packaging/hyperframes/package-lock.json` | Apache-2.0 (graph: MIT/Apache-2.0/ISC/BSD/0BSD/CC0, plus LGPL-3.0-or-later libvips in sharp's prebuilt binaries) | Local frame capture and encoding, installed by `aether install-renderer` (`npm ci`) into `tools/hyperframes/` and run directly (no `npx`). No cloud service, account or telemetry (`HYPERFRAMES_NO_TELEMETRY=1`). |
| chrome-headless-shell (Chrome for Testing) | 152.0.7977.30, pinned by the HyperFrames CLI; tree digest stamped at provisioning | Chromium BSD-3-Clause + bundled third-party licences (`LICENSE.headless_shell` next to the binary) | The browser HyperFrames captures frames with, provisioned into `tools/hyperframes/` and passed explicitly (`HYPERFRAMES_BROWSER_PATH`). |
| HyperFrames source fork | commit `da8c087c` | Apache-2.0 | Optional development checkout (`install.ps1 -WithHyperFramesSource`). |
| kokoro-onnx | 0.6.1 | MIT | ONNX inference wrapper for Kokoro TTS. |
| Kokoro-82M v1.0 model + voices (hexgrad/Kokoro-82M, ONNX export from thewh1teagle/kokoro-onnx release `model-files-v1.1`) | SHA-256 in `aether.lock.json` | Apache-2.0 | Speech synthesis. Downloaded to `models/kokoro/`, never committed. |
| onnxruntime | 1.32.0 | MIT | CPU inference (`CPUExecutionProvider`). |
| phonemizer | 3.6.0 | **GPL-3.0** | Text-to-phoneme step of kokoro-onnx (imported at runtime, not redistributed). |
| espeak-ng (shipped in `espeakng-loader` 0.2.4 wheel) | — | **GPL-3.0** | Phonemization backend loaded by phonemizer (not redistributed). |
| soundfile | 0.14.0 | BSD-3-Clause | WAV I/O. |
| numpy | 2.4.6 | BSD-3-Clause (and bundled permissive licenses) | Audio arrays. |
| FFmpeg | 9.1: Windows gyan.dev essentials build, Linux BtbN static `gpl` build; archive SHA-256 in `aether.lock.json` | GPL-3.0-or-later builds (LGPL core + GPL components such as libx264) | Normalization, transitions, assembly, probing. Invoked as an external program from `tools/ffmpeg/` (`aether install-ffmpeg`); a system FFmpeg is never replaced. |
| Rhubarb Lip Sync (DanielSWolf/rhubarb-lip-sync), optional | 1.14.0, archive and runtime SHA-256 in `aether.lock.json` | MIT; bundles Boost (BSL-1.0), CMU PocketSphinx / sphinxbase and the US-English acoustic model (BSD-2-style), Flite (BSD-like), fmt / GSL / TCLAP / Sound Change Applier (MIT/BSD). Full texts: `LICENSE.md` in the archive, kept next to the executable | Phoneme-based mouth cues, run by character-skill-build `tools/cues.py`. Provisioned only by `aether install-rhubarb` into `tools/rhubarb/` (git-ignored), never during production. |
| Google Chrome | installed by the user | Google Chrome Terms of Service | Headless rendering engine for scene timing and HyperFrames capture. |

**Using vs. distributing the GPL components.** phonemizer, espeak-ng and the FFmpeg builds are
GPL-3.0. Using them locally to make films puts no obligation on the films. If you ever ship a bundled
installer or binary that *includes* these components, the GPL then applies to that distribution.

## Distribution posture (A6 review) and open questions for the owner

Current posture: the Git repository contains only MIT-licensed engine code, pins and lock files. Every
third-party component is downloaded by the user's own provisioning run from its official source; FFmpeg,
Rhubarb, Node, Chrome and the HyperFrames CLI run as separate programs. Nothing is relicensed. These
points would need a decision (and possibly legal review) before any *bundled* distribution, such as an
offline installer that ships the tools, a container image, or a GUI product:

1. **GPL-3.0 (FFmpeg builds, phonemizer, espeak-ng).** A bundle that includes them must meet GPL-3.0
   (corresponding source or a written offer, licence texts). An LGPL-only FFmpeg build would avoid GPL for
   FFmpeg but drops libx264, which the pipeline uses.
2. **LGPL-3.0 libvips (sharp's prebuilt `@img/sharp-*` packages in the HyperFrames graph).** A bundle must
   allow replacing the library and carry the licence; sharp is optional in the HyperFrames CLI.
3. **GSAP (GreenSock Standard License, not OSI).** It runs inside every composition. Its terms restrict
   some uses (notably tools that compete with Webflow's visual animation builders). A future authoring GUI
   (Campaign B) should have this reviewed before it embeds or redistributes GSAP.
4. **Apache-2.0 components (HyperFrames, Kokoro weights, others).** Redistribution must keep LICENSE and
   any NOTICE files.
5. **chrome-headless-shell / Chrome for Testing.** Downloaded from Google's Chrome for Testing
   infrastructure. Redistributing the binary in a bundle needs the Chromium third-party licence set
   (`LICENSE.headless_shell`); confirm Google's terms for Chrome for Testing before bundling.
6. **Rendered films.** They contain the user's own screenplay, the rigs/backgrounds shipped with
   character-skill-build (MIT) and Kokoro speech (Apache-2.0 weights); no GPL code is embedded in a film.
   Music, fonts or images a user adds need their own licences.

**Owner decision (2026-12-02, end of A10).** AetherCartoonStudio is for the owner's **personal use only and will not
be distributed**. Questions 1, 2, 4 and 5 therefore do not apply (they concern bundled distribution) and are closed
as not applicable. Question 3 (GSAP): personal production of films is not a product that competes with Webflow's
visual animation tools; review again only if a GUI or tool is ever distributed to others. Terms re-read on
2026-12-02 (gsap.com/standard-license, "Standard 'No Charge' GSAP License", effective 2025-04-30, last modified
2025-05-30): free incl. commercial use for "Permitted Uses" ("any website, web application, or digital interface");
the only competition restriction is "Prohibited Uses": use "in tools that allow users to build visual animations
without code" that compete with Webflow's visual animation building capabilities; no attribution requirement (do not
remove GSAP's notices); Webflow may amend the terms by posting a new version. Question 6: the owner
accepts the stated composition of rendered films. Any future plan to distribute reopens questions 1-5.

**Fonts, music and assets.** The example screenplays use only the rigs, props and backgrounds shipped
with character-skill-build. Any music or images you add need their own suitable license.
