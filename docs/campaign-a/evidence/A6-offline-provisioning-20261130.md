# A6: reproducible provisioning and enforced offline production. Evidence (2026-11-30)

**Status:** implementation complete. **G6: PASS** on tested revision `e90069b` (CI 46423091834, section 9). Later
commits on the branch are documentation-only.
**Branch:** `campaign-a/a6-offline-provisioning` from main `50b24c7` (main CI 46397761635 on `50b24c7`: 4/4 success,
reconciled at start).
**Environment (local):** Windows 11, Python 3.11.9, Node 22.17.0, Chrome 158, character-skill-build `59e01db`
(clean), Kokoro ONNX CPU, Rhubarb 1.14.0; FFmpeg: system 9.1 gyan full at the start, then the pinned project-local
build (9.0.2 essentials from `83f7cca`, 9.1 essentials from `e90069b`). CI: windows-2022 and ubuntu-24.04.

## 1. Findings: reproduced before repair

| ID | Observation (before) | Repro | Repair / regression |
|---|---|---|---|
| NEW-A5-06 | Same Kokoro request gave 4 different WAV hashes (2 per process × 2 processes). The ONNX graph contains 11 random ops (`RandomUniformLike` ×7, `RandomNormalLike` ×4, sine-source generator); ORT seeds them per session from random_device and advances the stream per run, so audio also depended on call order. | scratch script; `test_real_kokoro_speech_is_reproducible_across_processes_and_order` fails on the old behaviour (mutation-checked) | `c0b3090`: fresh session per synthesis after `onnxruntime.set_seed(SEED)` (~0.7 s per synthesized line, 0 on cache hits); speech stage v3; key formula shared with the oracle. Unit regression with a fake keeping ORT stream semantics. |
| AC-11 (rest) | Renders via `npx --yes hyperframes@0.9.52`: 127-package graph resolved from caret ranges per machine at first use, no committed lock, no integrity check of what ran, render key held only `{cli version, node}`; `doctor` itself ran `npx --yes` (could install in the background). The CLI found **or downloaded** its own chrome-headless-shell into `~/.cache/hyperframes` and kept render-history copies there. Version drift itself not observed today (fresh resolution = local graph): static finding. | `npm view` ranges; npx cache lock inspected; CLI source (`browser-*.js`, `chunk-445BBSZS.js`) | `9a52338`: committed exact lock (lockfile v3, 126 packages, all with resolved URL + sha512; win32 + linux binaries); `aether install-renderer` (npm ci --ignore-scripts; byte-identical to the npx tree: 5540/5540 files), browser 152.0.7977.30 provisioned + passed explicitly, per-render disposable CLI cache; stamp with lock SHA-256 and CLI/browser tree digests; strict provenance re-hashes (~2.5 s) and keys renders on them. `tests/test_renderer.py` (15). |
| Installer exits | Sandbox under `…\sp ace Ωμέγα ü\repo`, forced `git clone` failure (exit 128): v0.1 install.ps1 continued through 2 more failing git calls, failing `pip install` and `pip check`, npx warm, and stopped only at doctor ("doctor reported a failure"). | `tests/test_installer.py` (Windows + Linux) | `881230e`: `Invoke-Checked` on every native command ("git clone … failed (exit 128)"). |
| Offline audit | Audit looked only at `src=`/`href=` in index.html and only on a fresh offline compile; compositions reused from cache were rendered unaudited (static finding). | `test_offline_render_refuses_a_composition_reused_from_cache` (mutation-checked) | `cf5bfe6`: `offline_audit.py` (attrs incl. srcset/poster/xlink, meta refresh, CSS url()/@import, JS fetch/XHR/WebSocket/EventSource/sendBeacon/Worker/imports/el.src=); runs after compile and right before every render. Calibrated: 15 real compositions clean, 17 positives, 9 real-bundle negatives. |
| **AC-10** | Under exactly the `--offline` child environment (dead `HTTP(S)_PROXY`, `npm_config_offline`, `AETHER_OFFLINE`), the probe reached the internet by DNS, TCP 1.1.1.1:443 and 8.8.8.8:53, UDP DNS query, direct HTTPS (Python) and Node `fetch`. | `scripts/ci/net_probe.py`; output below | `fd0c4cb`: Linux network-namespace boundary + qualification test; Windows monitoring. |
| Doctor | Pin mismatch of character-skill-build was a warning; no FFmpeg codec/filter, Node/Python version or Chrome-start checks. | `tests/test_doctor.py` | `cc921b7`: requirements from the lock; strict FAIL on pin/dirty; `--json` snapshot. |
| NEW-A5-07 | Linux CI used unpinned apt FFmpeg 6.1.1; Windows choco/winget latest. a5-phonemes `audio_mix` margin 2.0–3.7 dB on Ubuntu. | lock/CI inspection; A/B (section 6) | `83f7cca` pinned 9.0.2 (wrong choice: margin regressed on Windows), `e90069b` pins **9.1** on both platforms and requires ≥ 9.1 (section 6). |
| NEW-A6-01 | `offline_probe.ps1` reported `ExitCode` `$null` on Windows PowerShell 5.1 (no cached handle) and so always exited 1; `-Out` collided with env.ps1's `$out` (PowerShell names are case-insensitive). | local run | `fd0c4cb` |
| NEW-A6-02 | windows-2022 CI only: every strict E2E failed "provisioned browser changed": chrome-headless-shell writes `debug.log` next to its executable. Diagnosed with per-file stamp diffs (run 46412192748: `added: ['chrome-headless-shell-win64/debug.log']`). Not reproduced locally. | CI log | `5577c8d`: `CHROME_LOG_FILE` into the per-render cache; only that runtime log name is excluded from the browser digest (any other added file still fails; test). |
| NEW-A6-03 (recorded, not changed) | install.ps1 `Refresh-Path` reloads PATH from the registry, so on CI it used the image's Node 22.23.5 instead of setup-node's 22.17.0. The stamp/provenance record the Node actually used. | CI log | open, low |

AC-10 reproduction (local, the `--offline` child environment):
```
{"dns": "reached", "tcp:1.1.1.1:443": "reached", "tcp:8.8.8.8:53": "reached", "udp-dns:8.8.8.8:53": "reached",
 "https-python": "reached", "https-node-fetch": "reached", "loopback": "reached"}
```
(A TLS verification failure counts as "reached": a connection and handshake happened. Timeouts are "inconclusive" and
never count as blocked.)

## 2. AC-20 (scope)

The character studio of character-skill-build `59e01db2` (`studio/index.html`) loads GSAP 3.12.2 from cdnjs and
fonts from Google Fonts (inspected); generated compositions use vendored GSAP and pass the audit. Authoring UIs are
excluded from offline certification (`docs/OFFLINE.md`).

## 3. Isolation boundary and qualification (Linux)

`scripts/ci/netns-run.sh`: `sudo unshare --net` + `ip link set lo up` + `setpriv` back to the calling user/env; the
namespace must contain only `lo`. `tests/test_offline_isolation.py -k linux`, CI job `offline isolation enforced`:

| Run / SHA | Probe outside | Probe inside | Cold offline film (2 scenes) | vs online cold reference |
|---|---|---|---|---|
| 46409079230 / `cc921b7` (apt FFmpeg 6.1.1) | 6/6 reached | 6/6 blocked, loopback ok | produced, verify PASS, release-qualified | speech 5/5, compositions 2/2, **film MP4 byte-identical**, PCM identical, PSNR inf |
| 46412192748 / `96968f4` (pinned FFmpeg 9.0.2) | job success | job success | success | success |
| 46415374712 / `71b5ea6` (FFmpeg 9.0.2) | 6/6 reached | 6/6 blocked, loopback ok | + warm offline rerun: all stages reused, same film SHA | byte-identical film |
| **46423091834 / `e90069b` (FFmpeg 9.1)** | 6/6 reached | 6/6 blocked, loopback ok | cold verify PASS + warm rerun reused all, same SHA | speech, compositions, **film MP4 byte-identical**, PCM identical |

Declared tolerances (before the first run): speech and compositions byte-identical; audio PCM identical; video PSNR
≥ 40 dB min / 45 dB mean. Observed: byte-identical films.

**Windows: UNVERIFIED** (no OS boundary applied; needs an owner decision). Monitoring (`offline_probe.ps1`, sampled
TCP + UDP of the process tree, 250 ms): CI 46409079230 — 234 samples, 71 connections all loopback, 0 UDP endpoints,
exit 0; local — 67 samples, 81 connections all loopback. Sampling can miss short-lived sockets and cannot attribute
DNS done by the DNS Client service: not proof of isolation.

## 4. Provisioning

Locked/pinned: Python requirements, character-skill-build commit, Kokoro SHA-256, FFmpeg 9.0.2 archives (upstream
GitHub release digests), HyperFrames lock (sha512 per package), chrome-headless-shell 152.0.7977.30 (TOFU tree digest
`38b418114b47…`: identical locally and on windows-2022, i.e. the official download is byte-stable), Rhubarb.
Installers: `install.ps1` (checked native calls), `scripts/provision-linux.sh` (`set -euo pipefail`, no sudo needed).
Optional HyperFrames source checkout untouched and not built by default. Upstream worktrees unmodified.

## 5. Doctor

`aether doctor [--dev] [--quick] [--json FILE]`: python 3.11.x, node ≥ 22, FFmpeg ≥ 6.0 with libx264/aac/pcm_f32le
and scale/fps/format/xfade/acrossfade/concat/anullsrc/select/tile, pinned FFmpeg in use, Chrome starts headless,
character-skill-build pinned + clean (strict FAIL), Kokoro hashes, Rhubarb, locked runtime re-hashed. Never installs.
CI uploads `doctor.json` (dependency snapshot) from the e2e and offline jobs.

## 6. NEW-A5-07: cause found — FFmpeg older than 9.1

Step 1 (`83f7cca`, both platforms pinned to 9.0.2). CI 46415374712 on `71b5ea6`, all jobs green, worst `audio_mix`
margins:

| Production | windows-2022 | ubuntu-24.04 |
|---|---|---|
| a4-acceptance / a5-acceptance-auto | 20.2 dB | 21.2 dB |
| a4-hello | 19.1 dB | 18.8 dB |
| a5-phonemes rhubarb | **3.9 dB** (18.25 s) | **2.6 dB** (18.25 s) |
| a5-phonemes spectral | **2.8 dB** (18.25 s) | **3.4 dB** (21.4 s) |

Ubuntu was unchanged from apt 6.1.1 (A5: 2.0–3.7 dB), and Windows dropped from 15.3–20.5 dB (A5, FFmpeg 9.1). An
interim note in this branch called the FFmpeg hypothesis "refuted"; that was wrong (9.0.2 is also < 9.1).

Step 2: local A/B. a5-phonemes, `--lipsync spectral`, fresh roots, **byte-identical seeded speech** in every arm,
only FFmpeg changed:

| FFmpeg | worst margin | at | min dialogue SNR |
|---|---|---|---|
| 9.0.2 gyan essentials | 2.2 dB | 19.25 s | 27.2 dB |
| 9.1 gyan full | 20.8 dB | 1.6 s | 45.8 dB |
| 9.1 gyan essentials | 20.8 dB | 1.6 s | 45.8 dB |

The low margin follows FFmpeg < 9.1, not the build flavour and not the speech. Which component changed in 9.1
(encoder or resampler) is not isolated. Repair `e90069b`: 9.1 on both platforms (Windows gyan.dev 9.1 essentials;
Linux BtbN month-end `autobuild-2026-11-30-12-45` n9.1-7-gb19b76de55 gpl; upstream SHA-256s, layout checked) and
`requirements.ffmpeg.min_version` 9.1, so doctor flags an older system FFmpeg. No threshold changed. Final margins:
section 9.

## 7. Licences and distribution posture

`docs/LICENSES.md` (generated by `scripts/license_inventory.py`): 126 npm packages (MIT 82, Apache-2.0 20,
LGPL-3.0-or-later 10 + 4 mixed: sharp's libvips binaries, ISC 6, BSD-3 2, CC0 1, 0BSD 1), every Python distribution
(no undeclared licence; kokoro-onnx and espeakng-loader declare none in metadata, overridden from upstream LICENSE),
native tools/models. `THIRD_PARTY_NOTICES.md`: posture (nothing redistributed) and six open questions for the owner
before any bundled distribution. No relicensing.

## 8. Tests (local, Windows)

- Unit: **297 passed, 9 skipped** (skips: opt-in E2E files, the other OS's installer test, Windows shim on Linux).
- Real E2E + offline monitoring on pinned FFmpeg 9.0.2 (before `5577c8d`): **7 passed, 0 failed**, 1 skip (Linux
  namespace test), 18 min 45 s. Margins as CI in section 6 (a5-phonemes 2.2–4.1 dB).

## 9. CI on the candidate SHA

CI run **46423091834** on `e90069bb413734a93663ee5a004cd17cf2d46cbe`: **success, 6/6 jobs.** Counts from the JUnit
artifacts:

| Job | Tests | Passed | Failed | Skipped |
|---|---|---|---|---|
| unit (windows-2022) | 306 | 297 | 0 | 9 (opt-in E2E files, Linux installer test) |
| unit (ubuntu-24.04) | 306 | 292 | 0 | 14 (+ Windows-only tests) |
| e2e cold+warm render (windows-2022) | 6 | 6 | 0 | 0 |
| e2e cold+warm render (ubuntu-24.04) | 6 | 6 | 0 | 0 |
| offline isolation enforced (ubuntu-24.04) | 1 | 1 | 0 | 0 |
| offline monitoring only (windows-2022) | 1 | 1 | 0 | 0 |

`audio_mix` worst margins (FFmpeg 9.1, both runners):

| Production | windows-2022 | ubuntu-24.04 |
|---|---|---|
| a4-acceptance / a5-acceptance-auto | 22.8 dB | 22.7 dB |
| a4-hello | 20.8 dB | 20.5 dB |
| a5-phonemes rhubarb | **17.3 dB** (was 3.9) | **20.6 dB** (was 2.6) |
| a5-phonemes spectral | **20.5 dB** (was 2.8) | **15.9 dB** (was 3.4) |
| a4-silent | 70.0 dB | 70.0 dB |

Min dialogue SNR 40.9–47.7 dB (rule: 25 dB). NEW-A5-07 closed.

Strict doctor in the offline jobs: PASS on both runners, pinned FFmpeg in use (gyan 9.1 essentials /
BtbN n9.1-7-gb19b76de55), Node v22.17.0, `doctor.json` uploaded. Windows monitoring: 212 samples, 69 connections all
loopback, 0 UDP endpoints, exit 0 (monitoring, not enforcement).

**G6: PASS** for the qualified platform boundary: Linux x86-64 (`ubuntu-24.04`), enforced network-namespace isolation,
cold-cache film after provisioning, external probe blocked, toolchain/provenance report complete, all prior gates' E2E
tests still pass on both OS. **Windows offline enforcement: UNVERIFIED** (not claimed).

## 10. Limits

Windows offline enforcement UNVERIFIED; chrome-headless-shell pinned trust-on-first-use (no upstream checksums);
static audit cannot see run-time-built URLs (namespace enforces on Linux); the FFmpeg 9.1 component behind
NEW-A5-07 not isolated; NEW-A6-03 open; macOS/ARM unsupported; single CI provider; human review of A5 lip sync still pending.
