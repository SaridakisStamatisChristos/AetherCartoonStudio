# Campaign A checkpoint

Campaign B superseding checkpoint (owner request 2026-12-03): Campaign A is
historical; current integration work is on `campaign-b/ace-adoption`. See
`docs/campaign-b/STATE.md` for current authority, candidate revisions, evidence,
findings and rollback. The historical statements below that Campaign B is not
authorized are superseded by the owner's explicit request; retain them as history.

```yaml
campaign: ACS-A-1.0
lifecycle: PERFORMANCE_INSPECTED   # exploratory results recorded; no production defaults changed
branch: perf/video-speed-inspection
head: ab162e017811913e0ff12e7761fd10976b56848c   # benchmarked runtime; report-only commit follows, reconcile git HEAD
parent: ab162e017811913e0ff12e7761fd10976b56848c   # based on PR #12, not merged
baseline: 6175e1881096d8ea56b5d5bdfa83a6f3c4f4e9bb
last_accepted_milestone: A10   # PRs #1-#10 merged by owner approval; A10 merge commit e4e8751; version 0.2.0 bump PR follows
active_milestone: post-A10 speed inspection   # research complete; Campaign B NOT authorized
requirements: [INV-01, INV-02, INV-03, INV-04, INV-05, INV-06, INV-07, INV-08, INV-09, INV-10]
post_a10_review:
  date: 2026-12-03
  scope: cache transaction integrity, dependency identity across runs, verification exit behavior
  baseline: 4b6603a226f3c9b22af156b3bd9c5dcebcc31dbc
  baseline_ci: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/46879138427 # inspected success; not candidate evidence
  findings: [NEW-RV-01, NEW-RV-02, NEW-RV-03, NEW-RV-04]
  local: "266be91: 403 passed / 11 expected skips; real E2E 3 passed / 0 skips; all four findings repaired"
  candidate_ci: "PASS on ab162e0: run 47056384185, all 6/6 jobs success; both E2E and both offline no-skip gates passed"
  pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/12 # ready for review, not merged
  evidence: docs/campaign-a/evidence/REVIEW-20261203.md
speed_inspection:
  date: 2026-12-03
  runtime_revision: ab162e017811913e0ff12e7761fd10976b56848c
  workload: "a-day-out, 69.8 seconds, 1080p30 looks, cold then warm, n=1 per profile"
  baseline: "PASS; cold 397.77 s, warm 35.05 s, 1 capture worker; free RAM initially 3059 MB"
  scene_release_serial_2_workers: "EXPERIMENTAL PASS; cold 304.14 s, warm 33.14 s; byte-identical film; free RAM initially 3875 MB"
  utterance_release_ahead_2_workers: "REJECTED; memory guard stopped child at 68.71 s; no verified film"
  limits: "different initial free RAM confounds total-gain attribution; one machine/n=1; not a new qualified production mode"
  production_changes: none
  evidence: docs/campaign-a/evidence/PERF-20261203.md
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
  G7:
    status: PASS                 # CI 46505872292 on ea1d123: 6/6 jobs; unit 332 (0 fail) both OS, real E2E 7/7 (0 skips) both OS, offline enforced 1/1 (ubuntu), Windows monitoring 1/1
    tested_revision: ea1d123     # first CI run 46504947184 on 3a92d0e failed: ubuntu apt FFmpeg < 9.1 keeps AAC end padding (test made version-aware); a model-dependent unit skip (moved to integration)
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/7 (base main; awaiting owner merge decision)
    evidence: docs/campaign-a/evidence/A7-cpu-performance-20261130.md; docs/PERFORMANCE.md
    environment: local Windows 11, Ryzen 9 7845HX 12C/24T, 15.2 GB (3-7 GB free); unit 322 passed / 10 skipped locally
    limitation: benchmarks n=1 by owner decision; one machine; 2- and 5-minute fixtures FAIL lip-sync checks (see A8 brief); no claim for other machines
  G8:
    status: PASS (amended scope)   # owner amendment 2026-12-01: 1- and 2-minute fixtures only; 5/10/30-minute runs removed for now (no claim)
    tested_revision: 1e73b7a   # CI 46724190218 (push): 6/6 jobs; unit 363/11 skips (win), 358/16 (ubuntu), 0 fail; real E2E 8/8 (0 skips) both OS incl. the real sound-effects film + 8 SFX negatives; offline 1/1 + 1/1. Local: 1-minute A8 fixture cold+warm PASS at b3b231f; calibration 164/166 (2 N/A); 2-minute fixture PASS at d0533a4
    ci_history: 56897dc E2E failed both OS (stale all-PASS assertion: sfx N/A on the acceptance film; fixed in 1e73b7a); PR runs on b3b231f and 1e73b7a cancelled by a stalled apt FFmpeg step (infrastructure; bounded retries in 7f068b3, CI-only)
    pr: https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/pull/8 (MERGED by the owner 2026-12-01 as c86acfa)
    final_ci: PR head abe3124 (code = 1e73b7a + CI/doc changes): push run 46732823391 6/6 (unit 363/11 win, 358/16 ubuntu, 0 fail; E2E 8/8 both OS, 0 skips; offline 1/1 + 1/1); PR run 46732839948 6/6 after one re-run of an infra failure (Rhubarb download HTTP 500)
    evidence: docs/campaign-a/evidence/A8-long-form-20261201.md; docs/campaign-a/evidence/A8-lipsync-20261201.md
    environment: local Windows 11, Ryzen 9 7845HX, 15.2 GB (1.4-3.5 GB free during runs); unit 363 passed / 10 skipped locally
    limitation: NEW-A8-05 open (motion false failure after an edit; fails safe); n=1; one machine; 2-minute fixture not re-run after the A8 oracle changes (owner 1-minute rule)
  G9:
    status: PASS (accepted: PR #9 merged by the owner 2026-12-02 as d2df8e2)   # independent review PASS WITH FINDINGS on e61cb28, P1 fixed in 9b38e9b and re-checked
    tested_revision: 9b38e9b   # candidate code; later commits are docs/STATE only
    ci: fresh-provisioning dispatch 46827418622 on 9b38e9b 6/6 (unit 375/11 win, 370/16 ubuntu, 0 fail; E2E 8/8 both OS 0 skips; offline 1/1 + 1/1; no cache restores). Earlier: push 46777908129 6/6 (e61cb28), fresh 46770771692 6/6 (3c73f54). Cancelled runs (concurrency per ref) are listed in evidence section 6 and do not count
    local: unit 375/11 (9b38e9b); motion calibration 103/103 pos PASS, 66/66 frozen neg FAIL (9b38e9b); mutation 16/16 detected (9b38e9b); 1-minute A8 fixture cold+warm PASS (9b38e9b, film identical to A8); A4 negatives 164/166 + 2 N/A (369d2d3); real E2E 9/1 skip local (3c73f54)
    evidence: docs/campaign-a/evidence/A9-release-qualification-20261202.md; docs/SECURITY.md
    decisions: owner 2026-12-01 - independent reviewer = fresh agent session; Windows offline unsupported for certification; long-form = films <= 1 minute; dependency scans with online advisory lookups
    limitation: n=1; one machine; films <= 1 minute only (no long-film claim); Windows offline not enforced; motion peak no longer separates frozen negatives (mean does); P2 risks SEC-2/3/5 open; six licence questions open; NEW-A8-05 calibration not blind; 1-minute fixture audio_mix margin 2.2 dB (unchanged since A8)
  A10:
    status: ACCEPTED (PR #10 merged by the owner 2026-12-02 as e4e8751; fresh CI 46854200574 6/6 on 11c9c57, PR CI 46867351723 6/6 on ea2a8f2)
    evidence: docs/campaign-a/evidence/A10-release-handoff-20261202.md; docs/RELEASE-NOTES-v0.2.0.md; CHANGELOG.md; docs/SCHEMAS.md; docs/ACE-CONTRACT.md; docs/sbom/; tests/fixtures/reference/SUITE.json; docs/campaign-a/evidence/INDEX.md
    done: SEC-2 hash-pinned Python deps (--require-hashes everywhere), SEC-3 portable manifest/verify, SEC-5 pytest 9.0.3; local productions at 0592f19 (1-min fixture cold+warm, hello, a-day-out) verified and MATCH the reference suite
    owner_decided: 2026-12-02 licence questions closed - personal use only, no distribution (THIRD_PARTY_NOTICES.md); GSAP: no competing product
    owner_decided_release: 2026-12-02 merge + bump to 0.2.0 (own PR); NOT tagged (owner said merge and bump)
  AC-14: {state: reproduced+repaired (bb8f876), note: "verifier audio 515 MB at 10 min -> ~40 MB any length; crops 2.9 GB -> 194 MB", regression: tests/test_audio_bounded.py, tests/test_bounded_crops.py, evidence/A7-ac14-equivalence.py (0 line diffs, real films + 6 negative controls)}
  AC-15: {state: measured experiment (1fce604), note: "GPU capture uses less CPU but is not reproducible (~20 % of frames differ run to run); software capture default, GPU opt-in, mode in render key"}
  NEW-A7-01: {state: found-by-oracle+repaired (bc541be), note: "-shortest AAC rounding shortened silent-scene audio; later scenes ~5.3 ms early per silent scene; audio_mix -33.9 dB", regression: test_silent_part_audio_is_exactly_as_long_as_its_video}
  NEW-A7-02: {state: open, low, note: "DOM probe layout values vary in the 3rd decimal run to run (probe.js rounds boxes to 0.01 px); verdicts unaffected"}
  NEW-A7-03: {state: reproduced+repaired (63c8138), note: "ROI slid off the mouth while the speaker leaned; ROI now anchored to the probed mouth-group origin. Calibration 79/79 lines PASS (was 78/79), worst loss -0.010; negatives 156/158 (2 N/A); 2-min fixture publishes (cold+warm PASS at d0533a4)", regression: test_mouth_roi_follows_the_mouth_group_while_the_speaker_leans, evidence: evidence/A8-lipsync-20261201.md}
  NEW-A7-04: {state: reproduced (clip level), closed - no action (owner decision 2026-12-01), note: "two independent timing oracles both FAIL their own validation; no change to cues or rule; no forced aligner; the 2 lines are in the 5-min fixture, now outside G8"}
  NEW-A7-05: {state: deferred (owner amendment 2026-12-01), note: "5-min only; 5/10/30-min work removed from A8 for now"}
  NEW-A8-01: {state: repaired (63c8138), note: "tests/a4_mutants.disconnected_mouth_film wrote raw.mp4 inside the composition copy for a relative work path (harness only; CI uses absolute tmp_path)"}
  NEW-A8-02: {state: implemented+verified (820a487, b3b231f), note: "scene sounds supported: validation, content-hashed assets, required check sfx (binding + schedule vs probe action steps + per-sound audio), mix model incl. sounds; 1-min A8 fixture PASS; 8/8 SFX negatives caught", regression: tests/test_sfx.py, tests/a4_mutants.py SFX_MUTANTS}
  NEW-A8-03: {state: reproduced+repaired (820a487), note: "mouth closed references from the lowest quarter could be half-open (edited lines with a pause, r 0.758); now also within 0.1 of the line's minimum: positives 204 -> 211/211, min r 0.953", regression: test_closed_references_are_near_the_lines_minimum_opening}
  NEW-A8-04: {state: reproduced+repaired (820a487), note: "continuity reported an idle cast member (no action steps) missing; probe rig registry", regression: tests/test_continuity_registry.py}
  NEW-A8-05: {state: reproduced+repaired (d1a4e11), note: "limb-level motion: probe limb boxes; limb crop at the body's downscale and the body's quarter-pixel camera shift; calibration 103/103 positives PASS (body-only 100/103), 66/66 frozen negatives FAIL; 3 intermediate versions rejected (frozen_pan passed)", regression: test_motion_thin_limb_swing_is_measured_on_the_limb, test_limb_change_uses_the_bodys_subpixel_camera_shift}
  NEW-A9-01: {state: reproduced(synthetic)+repaired (621cd06), note: "main CI c86acfa Windows offline monitor: ffmpeg[4084] -> 34.54.185.247:443 = PID reuse misattribution in the A6 monitor; live-tree attribution by PID + creation time", regression: tests/test_offline_attrib.py, evidence/A9-repro-offline-attrib.ps1}
  NEW-A9-02: {state: reproduced+repaired (e61cb28), note: "relative AETHER_BUILD/CACHE/OUTPUT made every compile fail (scene.py got a relative scene.json path); Settings makes roots absolute", regression: test_relative_root_settings_are_made_absolute}
  NEW-A9-04: {state: found-by-independent-review+repaired (9b38e9b), note: "P1 fail-open: limb crop with no overlap at the body's shift gave inf -> PASS on a frozen film; P2 crash on a tiny limb crop; NaN = not measured, body value kept", regression: test_unmeasurable_limb_crop_never_counts_as_motion}
  NEW-A9-03: {state: repaired (369d2d3), note: "3 mutants survived the unit suite (cache_omit_assets, false_success_cli, timestamp_audio_shift); regression tests added, 16/16 detected"}
  NEW-A8-06: {state: fixture defect repaired (820a487), note: "full-scale clipped whoosh was limited again in the render chain -> audio_mix (correct verdict); fixture sounds now -6 dBFS peak; docs: keep sounds <= -6 dBFS"}
  NEW-A7-06: {state: informational, note: "HyperFrames x264 uses -threads = logical CPUs (~0.85 GB RSS); film bytes can differ across machines"}
  # Resume protocol: read CLAUDE.md, AGENTS.md, docs/CAMPAIGN-A.md and this file; reconcile git/CI; start at next_action. Do not repeat A1-A3.
operations: []
next_action: "Review the measured speed investigation. The next implementation candidate is budgeted TTS lifetime/preparation/capture scheduling, with matched-memory holdout tests before default changes. PR #12 is green and awaits owner merge approval. No tag or Campaign B authorization."
blockers: []
rollback: "The performance branch contains reports/research protocols only; leaving it unmerged retains all defaults. Review fixes remain on PR #12; main is 4b6603a. Historical v0.1 anchor is 6175e18. No user files or forks modified."
```

## Resuming in a new session ("continue development")

0. The owner may say only "start a9" or "continue development": both mean this procedure, starting at `next_action`.
1. Read `CLAUDE.md`, `AGENTS.md`, `docs/CAMPAIGN-A.md` (only the section of `active_milestone` + sections 4-7) and this file.
2. Reconcile: `git fetch`, `git status`, `git log --oneline -5 origin/main`, `gh pr list`, latest CI on main. If anything
   differs from this checkpoint, reconcile first and record it here.
3. Start at `next_action`. Do not repeat accepted milestones. Reproduce before fixing; revision-scoped evidence in
   `docs/campaign-a/evidence/`; update this file after every gate; PR per milestone; merge only on the owner's explicit
   approval; stop and ask at the end of a milestone's full implementation.
4. Owner preference (2026-11-30): inside a milestone, decide oracle/threshold questions on labelled evidence and disclose
   them in the evidence file instead of asking; never merge on red CI (re-check the PR's own CI before merging).
5. Owner rules (2026-12-01): test films <= 1 minute for every render AND every re-verification run (not the 2-minute
   film, not even a kept copy); "rerender only the failures" means re-run only the failed tests; work through the
   agreed list without pausing between items ("don't stop until finished"), still ask at milestone end.

## A9 starting brief (written at the end of A8, 2026-12-01)

- **State at handoff**: A8 merged (#8, `c86acfa`). G8 PASS on the owner-amended scope (1- and 2-minute fixtures; the
  5/10/30-minute runs are removed for now: no long-film claim anywhere). Evidence:
  `evidence/A8-long-form-20261201.md`, `evidence/A8-lipsync-20261201.md`. Main CI on `c86acfa` was running at
  handoff: confirm it first.
- **First work item: NEW-A8-05** (owner: fix in A9). `motion` refuses a correctly animated film when a small
  character's only motion is a thin limb (sam's right-arm swing, `batR`/`cangR` 26-29 degrees) and some sample pairs
  span camera cuts. Reproducer: the kept films `reports/a8/ops1/out/*/failed/*` (s01-narrated sam: peak 3.15, mean
  1.70 < 1.9, rho -0.06 < 0.7). If `reports/` was cleaned, regenerate with
  `docs/campaign-a/evidence/A8-operations.py reports/a8/ops1 examples/bench/longform-a8-1min.screenplay.json`
  (1-minute film; its interrupt step edits s01).
  - Already measured and REJECTED (do not retry): dropping pairs whose rig box changes width > 10 % (breaks bella in
    a-day-out x2; sam rho only 0.45); a top-5 % pixel statistic with the same thresholds (19/66 frozen negatives pass).
  - Direction agreed: a **limb-level measurement**. Have the probe report the moving parts' own boxes (the rig's arm /
    leg groups, as `momG` for the mouth via `getScreenCTM`: see `probe.js` `origin()` and `probe_registry.js`) and
    measure rendered change there for pairs whose pose change is in that limb.
  - Calibrate with the same harnesses: positives = the 7 A5 films + `longform-a8-1min` + the 3 failing ops films;
    negatives = the kept `reports/a8/negs3/mut/*/frozen*` (66 characters, all must still FAIL) plus
    `A4-calibrate.py` (166 controls: 164 must fail, 2 are N/A). Thresholds stay, unless a new statistic gets its own
    disclosed calibration with clean separation.
- **Then G9** (docs/CAMPAIGN-A.md, A9): freeze the candidate SHA + dependency set; fresh isolated provisioning; full
  unit/integration matrix and regressions; offline isolated E2E; targeted mutation operators (cache input omission,
  lock bypass, false success, stale artifacts, timestamp shifts, missing audio, wrong actor, suppressed verifier
  failure, offline network attempt) reported as detected / survived / equivalent / unresolved; threat-model review
  (trusted local input, path escape, secrets, asset execution incl. the new WAV sound assets, supply chain, privacy);
  dependency + licence scan with reproducible tools; README/CLI/manifest schema and backward-compatibility review (A8
  added the `sfx` check, manifest asset `fields`, probe `rigs` / `mouth_origin` / step `off`). An independent
  reviewer must verify the evidence and negative controls (a fresh session or the owner, not the author).
- **Still open, owner-level**: six licence questions in THIRD_PARTY_NOTICES.md before any bundled distribution;
  Windows offline enforcement method; A5 human review of rhubarb vs spectral (phonemes films). NEW-A7-04: no action.
  NEW-A7-05: deferred with the long films.
- **Useful tools from A8**: `scripts/bench/longform.py --profile a8 --minutes 1` (+ `scripts/bench/sfx.py`) for the
  1-minute SFX fixture; `docs/campaign-a/evidence/A4-calibrate.py` (saves `summary.json` after every control; SFX
  mutants skip films without sounds); `A8-operations.py` (edits, assets, sound asset, kill + resume, batch,
  concurrency); the `reports/a8/motion_policy.py` / `mouth_policy.py` pattern for before/after oracle comparisons
  (git-ignored; copy the pattern if `reports/` was cleaned).
- **CI notes**: the Linux unit job uses the pinned FFmpeg installer (apt hung 3 times). Infra failures seen in A8: apt
  mirror stalls and a Rhubarb download HTTP 500. Re-run once, then diagnose (two-attempt rule).
- **Machine**: other applications often leave only 1.2-3.5 GB free RAM; the engine sizes capture workers from free
  RAM (800 MB each) and keeps a 1 GB reserve. Never edit engine code while a render or verification run is going.

## Local environment facts (Windows dev machine, end of A6, updated end of A7, 2026-11-30)

- Python 3.11.9 venv `.venv`, Node 22.17.0, Chrome 158 (system, used by the compiler), character-skill-build `59e01db`
  at `~/character-skill-build` (clean, read-only), Kokoro model in `models/kokoro`.
- Provisioned project-local tools (git-ignored): `tools/ffmpeg/9.1-windows-x64` (pinned FFmpeg, first on PATH),
  `tools/hyperframes/0.9.52` (locked CLI + chrome-headless-shell 152.0.7977.30, stamp `.aether-renderer.json`),
  `tools/rhubarb/1.14.0-windows-x64` (so `lipsync auto` selects Rhubarb). `aether doctor` verifies all of them.
- Unit: `.venv/Scripts/python.exe -m pytest -q` (~50 s, 323 passed / 9 skipped at the end of A7). Full real E2E + offline monitoring:
  `AETHER_INTEGRATION=1 .venv/Scripts/python.exe -m pytest tests/test_integration.py tests/test_offline_isolation.py`
  (~19 min, 7 tests + 1 Linux-only skip). The Linux enforced-isolation test runs only in CI (job `offline`).
- CI jobs per push: unit (2 OS), e2e cold+warm render (2 OS, ~20-40 min), offline (ubuntu enforced / windows
  monitoring). A required job missing, skipped or cancelled is not green.
- Calibration harnesses: `docs/campaign-a/evidence/A4-calibrate.py`, `A5-measure.py`, `A5-motion-calibrate.py`;
  raw local logs and CI artifact downloads live in `reports/a6/` and `reports/a7/` (git-ignored; A7 keeps the 1-, 2-
  and 5-minute work trees with their generations under `reports/a7/work/`).
- Benchmarks (A7): `. .\scripts\env.ps1` first, then `python scripts\bench\bench.py produce <screenplay> --label L
  --repeats 1 --keep`; renders default to software capture, workers from free RAM (docs/PERFORMANCE.md).

## Notes for resuming

- Forks are read-only. character-skill-build `59e01db2` and hyperframes `da8c087c` were both clean at the start of A1.
- Merging and releasing require owner approval. Campaign B is not authorized.
