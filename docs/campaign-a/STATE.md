# Campaign A checkpoint

```yaml
campaign: ACS-A-1.0
lifecycle: ACTIVE
branch: main   # A6 merged (PR #6) with owner approval; A7 starts on a new branch campaign-a/a7-cpu-performance from main
head: (main after the PR #6 merge; reconcile with git on resume)
parent: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb   # v0.1 audit anchor (previous main)
baseline: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
last_accepted_milestone: A6   # PRs #1-#6 merged into main by owner approval (tested SHAs 5f6ea34, c52b01d, 88a4895, 94b85b0, 83570a7, e90069b are ancestors of main)
active_milestone: A7
requirements: [INV-01, INV-02, INV-03, INV-04, INV-05, INV-06, INV-07, INV-08, INV-09, INV-10]
gates:
  G1:
    status: PASS                # CI run 46293274997 on 58b99ec: 4/4 jobs success, e2e 0 skips on both OS
    tested_revision: 5f6ea34 (CI 46293837125; 58b99ec also green, CI 46293274997)
    environment: local Windows 11 / Py 3.11.9 / Node 22.17.0 / FFmpeg 9.1; CI windows-2022 + ubuntu-24.04
    evidence: docs/campaign-a/evidence/A1-baseline-6175e18-20261129.md
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/1
    limitation: A1 is the foundation only. Upstream HyperFrames source tests are not part of CI (known Windows failures, see VERIFICATION.md)
findings:
  AC-01: {state: repaired+verified (CI 46293274997), evidence: A1 evidence (static: no workflows at anchor), fix: .github/workflows/ci.yml}
  AC-12: {state: reproduced+repaired, regression: tests/test_validation.py, evidence: evidence/A1-repro-ac12.py}
  AC-19: {state: reproduced+repaired, regression: tests/test_integration.py (isolated roots, invocation asserts)}
  G2:
    status: PASS                # CI 46295370951 on c52b01d: unit 133 + real E2E 2/2 (0 skips) on windows-2022 and ubuntu-24.04; INV-05 a-day-out re-render 9/9
    tested_revision: c52b01d
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/2 (base campaign-a/a1-ci-baseline)
    evidence: docs/campaign-a/evidence/A2-cache-integrity-20261129.md
  AC-02: {state: reproduced+repaired, regression: tests/test_cache_integrity.py, tests/test_integration.py::test_selective_rebuild_corruption_recovery_and_force}
  AC-04: {state: reproduced(static)+repaired, regression: test_fingerprint_tracks_relevant_content_not_head_only, test_strict_policy_*}
  AC-05: {state: reproduced+repaired, regression: test_truncated_media_*, test_cache_hit_requires_matching_digest_*, test_tampered_or_truncated_wav_*}
  AC-06: {state: reproduced+repaired, regression: test_force_bypasses_speech_cache, E2E force step}
  AC-11: {state: partially repaired (TTS + tool identities in keys; strict pin policy); remaining: npm transitive lock for HyperFrames -> A6}
  AC-12: {state: path confinement added in A2 (assets.resolve)}
  G3:
    status: PASS                # CI 46298543584 on 88a4895: unit 145 + real E2E 3/3 (0 skips) on windows-2022 and ubuntu-24.04
    tested_revision: 88a4895
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/3 (base campaign-a/a2-cache-integrity)
    evidence: docs/campaign-a/evidence/A3-concurrency-20261129.md
  AC-03: {state: reproduced+repaired, regression: tests/test_concurrency.py, E2E concurrency step}
  AC-14: {state: partially repaired (bounded subprocess output); verifier full-PCM decode remains -> A7}
  AC-17: {state: reproduced+repaired, regression: E2E portability step}
  AC-18: {state: reproduced+repaired, regression: E2E sidecars step + verify 'sidecars' check}
  INV-04-publish-before-verify: {state: reproduced+repaired, regression: E2E failed-verification step, test_publication_pointer_*}
  NEW-A2-01: {state: reproduced+repaired, note: "renderer writes work files into composition folder; render now uses disposable copy"}
  G4:
    status: PASS                # CI 46311776308 on 94b85b0: unit 197 (0 fail) + real E2E 4/4 (0 skips) on windows-2022 and ubuntu-24.04; A4 negatives 32/32 both OS
    tested_revision: 94b85b0
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/4 (base main; awaiting owner merge decision)
    evidence: docs/campaign-a/evidence/A4-av-acceptance-20261129.md
    limitation: cue-lag and motion thresholds tuned with a-day-out in view (disclosed); mouth margin 0.837 vs 0.8; no ASR; phoneme accuracy -> A5
  AC-07: {state: reproduced+repaired (rendered-mouth check vs DOM probe), regression: test_av_acceptance mouth tests, E2E disconnected_mouth re-render; phoneme accuracy -> A5}
  AC-08: {state: reproduced+repaired (acoustic NCC + residual), regression: test_audio_counterexamples_fail, E2E tone/shift/swap/wrong-voice}
  AC-09: {state: reproduced+repaired (N/A scopes + expected silence), regression: test_dialogue_free_film_expects_silence, E2E a4-silent}
  AC-13: {state: reproduced+repaired (strict SRT start+end), regression: test_srt_counterexamples}
  AC-16: {state: reproduced+repaired (authored-timeline frame oracle), regression: test_frame_timing, test_truncated_film_*, evidence/A4-repro-ac16.py}
  NEW-A4-01: {state: reproduced+repaired, note: "simultaneous speech -> SRT out of start order", regression: test_srt_orders_simultaneous_lines_*}
  NEW-A4-02: {state: reproduced+repaired, note: "v0.1 silence check built gaps across overlapping lines (false FAIL)", regression: E2E a4-acceptance}
  NEW-A4-03: {state: found-by-oracle+repaired, note: "normalize dropped the last frame of dialogue-free scenes (ms rounding + -shortest)", regression: test_normalize_keeps_last_frame_of_silent_scene}
  NEW-A4-04: {state: found-on-holdout+repaired, note: "mouth ROI fixed-size under camera zoom; dr_lee host id dr-lee", regression: test_mouth_follows_through_camera_zoom, test_probe_host_ids_*}
  G5:
    status: PASS                  # CI 46391493709 + 46391501730 on 83570a7: unit 235 (0 fail) + real E2E 5/5 (0 skips), windows-2022 and ubuntu-24.04, both runs
    tested_revision: 83570a7   # first passed on ce7befb (CI 46377419693); re-decided after NEW-A5-05
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/5 (base main; merged with owner approval)
    evidence: docs/campaign-a/evidence/A5-lipsync-20261130.md (+ .json)
    limitation: oracle changes (cue phi A neutral; mouth same-scale reference; motion peak 2.1 + rho alternative) fitted on 7 local films, not blind; no human review yet; no perceptual claim; transcript-assisted Rhubarb deferred; macOS/ARM unsupported
  AC-07-A5: {state: repaired+verified (CI 46377419693): backend choice, record, label check, rendered mouth on Rhubarb films both OS}
  AC-11-rhubarb: {state: reproduced+repaired (pinned TOFU digests, runtime digest, explicit install), regression: tests/test_lipsync.py}
  NEW-A5-01: {state: reproduced+repaired, note: "Rhubarb.exe fails on paths >= 260 chars", regression: test_shim_gives_rhubarb_a_short_copy_of_long_paths}
  NEW-A5-02: {state: reproduced+repaired, note: "A4 motion mean diluted by small-gesture pairs", regression: test_a5_lipsync_backends, evidence/A5-motion-calibrate.py}
  NEW-A5-03: {state: reproduced+repaired, note: "mouth reference at another camera scale during a fast push", regression: A4-calibrate hold:a-day-out-rh}
  NEW-A5-05: {state: reproduced+repaired, note: "audio_mix flaked on correct films: render chain attenuates 5-8 kHz content-dependently; residual now on 0-5 kHz", regression: E2E (2 CI runs), evidence section 9}
  NEW-A5-06: {state: reproduced+repaired (c0b3090), note: "11 random ops in the Kokoro graph; seeded fresh session per synthesis; Linux offline vs online films byte-identical", regression: test_speech_is_independent_of_order_and_process, test_real_kokoro_speech_is_reproducible_across_processes_and_order}
  NEW-A5-07: {state: cause found + repaired (e90069b), note: "audio_mix margin 2-4 dB on FFmpeg < 9.1 (apt 6.1.1, 9.0.2), 20.8 dB on 9.1 with identical speech; FFmpeg 9.1 pinned both OS, min 9.1; component inside 9.1 not isolated", evidence: A6 section 6}
  NEW-A5-04: {state: kept as true detection, note: "spectral 'Yes!' cues phi 0.32", regression: E2E allows only that line/reason}
  G6:
    status: PASS                 # CI 46423091834 on e90069b: 6/6 jobs; unit 306 (0 fail) both OS, real E2E 6/6 both OS, enforced offline isolation 1/1 (ubuntu), Windows monitoring 1/1
    tested_revision: e90069b
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/6 (base main; merged with owner approval)
    platform_boundary: "Linux x86-64 enforced (network namespace, loopback only); Windows UNVERIFIED (monitoring only)"
    evidence: docs/campaign-a/evidence/A6-offline-provisioning-20261130.md
    limitation: Windows offline enforcement needs an owner decision; chrome-headless-shell pinned TOFU; static audit cannot see run-time URLs
  AC-10: {state: reproduced+repaired (fd0c4cb), note: "proxy env let DNS/TCP/UDP/HTTPS/Node fetch out; Linux netns boundary + intentional probe with positive control", regression: tests/test_offline_isolation.py (CI job offline)}
  AC-11: {state: repaired (9a52338, 83f7cca, e90069b), note: "locked HyperFrames graph (npm ci, sha512), pinned chrome-headless-shell, no npx; pinned FFmpeg", regression: tests/test_renderer.py, tests/test_ffmpeg_tool.py}
  AC-20: {state: scoped, note: "character-skill-build studio/index.html loads GSAP from cdnjs + Google Fonts; authoring UIs excluded from offline certification (docs/OFFLINE.md)"}
  NEW-A6-01: {state: reproduced+repaired (fd0c4cb), note: "offline_probe.ps1 always exited 1 on PS 5.1 (null ExitCode); -Out collided with $out"}
  NEW-A6-02: {state: reproduced(CI)+repaired (5577c8d), note: "chrome-headless-shell writes debug.log next to its exe on Windows -> strict drift", regression: test_chrome_runtime_log_is_not_drift_but_other_files_are}
  NEW-A6-03: {state: open, low, note: "install.ps1 Refresh-Path makes CI use the image Node (22.23.5) instead of setup-node 22.17.0; Node actually used is recorded"}
  AC-15: {state: static, owner: per CAMPAIGN-A table}
  # Resume protocol: read CLAUDE.md, AGENTS.md, docs/CAMPAIGN-A.md and this file; reconcile git/CI; start at next_action. Do not repeat A1-A3.
operations: []
next_action: Start A7 (docs/CAMPAIGN-A.md section A7, gate G7: CPU performance and bounded resources) on a new branch campaign-a/a7-cpu-performance from main. First: confirm main CI on the PR #6 merge commit is green; then MEASURE before optimizing (see 'A7 starting brief' below): stage instrumentation (wall/CPU/peak RSS of the process tree, disk, cache hits, frames), a reproducible baseline benchmark on fixed fixtures (cold and warm, 3 repeats, median + spread), then reproduce the bounded-memory findings (AC-14 verifier full-PCM decode) before fixing. Owner decisions pending (non-blocking): Windows offline enforcement method, six licence questions in THIRD_PARTY_NOTICES.md before any bundled distribution, A5 human review of a5-phonemes rhubarb vs spectral.
blockers: []
rollback: "v0.1 is 6175e18. A1-A6 are merge commits on main; revert merge commits individually (#6, #5, #4, #3, #2, #1) if needed. No user files or forks modified."
```

## Resuming in a new session ("continue development")

1. Read `CLAUDE.md`, `AGENTS.md`, `docs/CAMPAIGN-A.md` (only the section of `active_milestone` + sections 4-7) and this file.
2. Reconcile: `git fetch`, `git status`, `git log --oneline -5 origin/main`, `gh pr list`, latest CI on main. If anything
   differs from this checkpoint, reconcile first and record it here.
3. Start at `next_action`. Do not repeat accepted milestones. Reproduce before fixing; revision-scoped evidence in
   `docs/campaign-a/evidence/`; update this file after every gate; PR per milestone; merge only on the owner's explicit
   approval; stop and ask at the end of a milestone's full implementation.
4. Owner preference (2026-11-30): inside a milestone, decide oracle/threshold questions on labelled evidence and disclose
   them in the evidence file instead of asking; never merge on red CI (re-check the PR's own CI before merging).

## A7 starting brief (written at the end of A6)

- Scope (CAMPAIGN-A A7): instrument stages (wall, CPU, peak RSS of the process tree, disk, cache hits/misses,
  frames, encoder/browser settings); measure before optimizing; bounded memory in the verifier (AC-14: it still decodes
  full-film PCM; stream/window it), bounded subprocess output (already streamed + tail since A3; re-check), no
  full-frame-sequence or huge contact-sheet arrays in RAM; worker/thread limits and a documented safe default; profile
  compile, frame capture, encode and verify separately. No speed claim without an equivalent workload; do not reduce
  frames, quality or coverage. GPU only as a measured experiment; CPU stays mandatory.
- Benchmarks: same machine and versions, fixed fixture hashes, cold and warm, 3 repeats, median + spread. Start with a
  ~1-minute reference and a scalable 5-minute fixture (none exists yet: build a scripted one; no paid/remote generation).
  Record actual CPU model, cores and usable RAM; never extrapolate to other machines.
- Known facts from A6 that matter for A7:
  - Render dominates wall time: the 38 s a-day-out cafe scene took ~1 m 40 s locally (capture 78 s, setup 20 s).
  - HyperFrames auto-selected "hardware gpu" capture locally (CI runners have no GPU). A7 should record the mode and
    measure `PRODUCER_BROWSER_GPU_MODE` software vs auto as an experiment; CPU/software must remain the qualified path.
  - Kokoro: a fresh seeded ONNX session per synthesized line costs ~0.7 s (determinism, NEW-A5-06); a candidate is
    reusing one session per line only if outputs stay byte-identical (they must: keep the A6 regression tests).
  - Strict provenance re-hashes the renderer trees (~2.5 s per production) and models; candidates for caching by
    (path, size, mtime) only with a test that tampering is still caught.
  - Linux CI offline films are byte-identical run to run: use that as the correctness oracle for "no regression".
  - The FFmpeg version changes audio fidelity (NEW-A5-07): any encoder/filter tuning must keep the `audio_mix`
    margins (CI e90069b: 15.9-22.8 dB) and the A4/A5 oracles unchanged; never move a threshold to fit.
- Open items carried: NEW-A6-03 (install.ps1 Refresh-Path selects the runner image Node on CI; low), Windows offline
  enforcement UNVERIFIED (owner decision), FFmpeg 9.1 component behind NEW-A5-07 not isolated (informational).
- Working lessons from A6: commit after each verified slice (a machine crash lost an uncommitted batch's commit step);
  a push to the branch cancels the running CI (concurrency group), so batch pushes and wait for long E2E jobs that
  carry evidence; per-file diagnostics beat single digests for CI-only failures.

## Local environment facts (Windows dev machine, end of A6, 2026-11-30)

- Python 3.11.9 venv `.venv`, Node 22.17.0, Chrome 158 (system, used by the compiler), character-skill-build `59e01db`
  at `~/character-skill-build` (clean, read-only), Kokoro model in `models/kokoro`.
- Provisioned project-local tools (git-ignored): `tools/ffmpeg/9.1-windows-x64` (pinned FFmpeg, first on PATH),
  `tools/hyperframes/0.9.52` (locked CLI + chrome-headless-shell 152.0.7977.30, stamp `.aether-renderer.json`),
  `tools/rhubarb/1.14.0-windows-x64` (so `lipsync auto` selects Rhubarb). `aether doctor` verifies all of them.
- Unit: `.venv/Scripts/python.exe -m pytest -q` (~35 s, 297 passed / 9 skipped). Full real E2E + offline monitoring:
  `AETHER_INTEGRATION=1 .venv/Scripts/python.exe -m pytest tests/test_integration.py tests/test_offline_isolation.py`
  (~19 min, 7 tests + 1 Linux-only skip). The Linux enforced-isolation test runs only in CI (job `offline`).
- CI jobs per push: unit (2 OS), e2e cold+warm render (2 OS, ~20-40 min), offline (ubuntu enforced / windows
  monitoring). A required job missing, skipped or cancelled is not green.
- Calibration harnesses: `docs/campaign-a/evidence/A4-calibrate.py`, `A5-measure.py`, `A5-motion-calibrate.py`;
  raw local logs and CI artifact downloads live in `reports/a6/` (git-ignored).

## Notes for resuming

- Forks are read-only. character-skill-build `59e01db2` and hyperframes `da8c087c` were both clean at the start of A1.
- Merging and releasing require owner approval. Campaign B is not authorized.
