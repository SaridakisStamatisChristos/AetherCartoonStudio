# A7 — CPU performance and bounded resources (evidence)

Branch `campaign-a/a7-cpu-performance` from main `c5820ff` (A6 merge). Commits `5e5a05a` .. `6f4ec68` plus this
document. Local machine: AMD Ryzen 9 7845HX (12 cores / 24 threads), 15.21 GB RAM (3-7 GB free during runs), Windows
11 10.0.26300, Python 3.11.9, Node 22.17.0, FFmpeg 9.1 (pinned), HyperFrames CLI 0.9.52 (locked), Rhubarb 1.14.0,
Kokoro ONNX on CPU. Raw logs, perf JSON and work trees are in `reports/a7/` (git-ignored).

**Benchmark protocol (owner decision, 2026-11-30):** ONE run per measurement (cold + warm), not three repeats; the owner
stopped the 3-repeat baseline after one repeat. Every number below is n=1 unless stated: no medians or spreads are
claimed, and free RAM at the start of a run (recorded) visibly changes render times.

## 1. Instrumentation (`5e5a05a`, `6e01734`)

- `aethercartoon/perf.py` (stdlib only): per stage wall, thread CPU, process RSS and peak RSS, POSIX children CPU;
  `logs/perf.json` per generation and `$AETHER_PERF` JSON lines for any command. Stages: provenance, lipsync_select,
  preflight, speech, compile, render (frames, fps, quality, canvas, free RAM, workers, GPU mode, HyperFrames phases from
  `@hf-progress`), normalize, evidence, assemble, manifest, verify and its sub-stages, publish.
- `scripts/bench/bench.py`: fresh roots per run, cold then warm, psutil samples of the whole process tree every 0.1 s
  (tree CPU, peak tree RSS, process count, minimum available RAM, system CPU), attributed to stages by timestamps;
  disk per root; film SHA-256 and verify status. `scripts/bench/longform.py`: deterministic scalable fixture
  (`longform-5min` sha `e4fecec4`, `longform-2min` sha `1b31bd6b` = the first five scenes of the 5-minute one).
- Test: `tests/test_av_acceptance.py::test_perf_instrumentation_does_not_change_the_report`.

## 2. Baseline (`6e01734`, a-day-out 70 s, n=1)

| | cold | warm |
|---|---|---|
| wall | 281.2 s | 38.4 s |
| process-tree CPU | 1187 s | 77 s |
| peak tree RSS | **7920 MB** | 3495 MB |
| minimum available RAM | **33 MB** (paging) | 3596 MB |
| film | `02e03c95`, verify PASS | same |

HyperFrames sized its capture pool from cores and TOTAL memory (5 workers on this laptop) and ran a ~10 s capture
calibration browser before every scene. Disclosed contamination: verifier code was edited while this run's verify stage
executed, so its verify timing is not used; the AC-14 "before" figures come from a separate worktree of `6e01734`.

## 3. AC-14 — verifier memory (reproduced, repaired, equivalent)

Reproducer `evidence/A7-repro-ac14.py` (synthetic films, fresh process, tracemalloc):

| film | A6 (full PCM arrays) | A7 (windowed) |
|---|---|---|
| 1 min | 53 MB | 38.5 MB |
| 5 min | 259 MB | 38.9 MB |
| 10 min | 515 MB | 40.2 MB |
| 30 min | not run | 45.5 MB |

Repair (`bb8f876`): film and clips decoded to temporary 16 kHz WAVs and read in windows; expected track built per
window (bit-identical to the A6 full track, tested at blend 0 and 15 frames); gain accumulated block-wise; residual on
padded blocks. Mouth/motion crops are decoded per scene span (`StreamedCrops`), uint8: resident peak 194 MB vs 2.9 GB
on the 5-minute film. The windowed check is ~2x slower (30-minute synthetic film: ~15 s).

Equivalence against the A6 code loaded from git (`evidence/A7-ac14-equivalence.py --ref c5820ff`): identical statuses,
0 per-line differences and identical margins on the real 5-minute film (traced 301 MB -> 48 MB) and on a-day-out plus
its six A4 audio negative controls (tone_gated, tone_added, muted, shifted, swapped, truncated: same verdicts both ways;
64 -> 39.7 MB). Regressions: `tests/test_audio_bounded.py` (memory 2 vs 12 minutes, bit-identity, decode failure,
tail), `tests/test_bounded_crops.py`.

## 4. Worker count and memory

The 5-worker pool of the baseline drove free RAM to 33 MB. The engine now passes `--workers N` (HyperFrames' own auto
rule, capped by memory available at render start). The explicit count also skips the per-scene calibration
(`b1101ad`: browser start-up 286 -> 137 s on the 5-minute film).

Memory model measured on software capture with a guard that kills a render below 1 GB free
(`evidence/A7-worker-sweep.py`, one 1149-frame scene): 3 workers 3.1 GB tree peak; 5 workers >= 4.5 GB and 7 workers
>= 5.5 GB within ~24 s (both stopped by the guard); per process: x264 encoder 0.84-0.88 GB (one thread per logical
CPU, set by HyperFrames, not configurable), Chrome renderer 0.29-0.55 GB, browser 0.12-0.16 GB, Node 0.15 GB. The
densest scene (14 clips, 1338 frames) with 3 workers peaked at 3.47 GB. Final rule (`6f4ec68`): 1200 MB fixed + 800 MB
per worker, both scaled by canvas area, 1024 MB always free. The first cut (1400 MB per worker, no base) rendered most
2-minute scenes with one worker at 2.9-3.7 GB free. Tests: `test_render_workers_follow_hyperframes_rule_and_available_memory`,
`test_no_worker_oversubscription`.

The 15 GB laptop is memory-bound: average CPU use during rendering was ~5-6 of 24 threads. No claim is made for other
machines; `docs/PERFORMANCE.md` documents the rule, the safe defaults and how to measure.

## 5. NEW-A7-01 — dialogue-free scenes shifted all later audio (found by the oracle, repaired)

The first 5-minute film (`bb8f876`) failed `audio_mix` (margin -33.9 dB). Cause: normalize built the silent track of a
dialogue-free scene with `-shortest`, and AAC packet rounding made it 9.194667 s for a 9.2 s scene; the concat then
moved every later scene ~5.3 ms earlier per silent scene. Not a checker change: the A6 checker gives the same verdict.
Repair (`bc541be`): silent audio trimmed to the exact sample count of the video's frame count. Regression
`test_silent_part_audio_is_exactly_as_long_as_its_video` (276/30, 53/24, 864/30, 1/30). After: margin +6.4 dB on the
5-minute film, 11.4 dB on the 2-minute film, 13.4 dB on a-day-out (unchanged).

## 6. GPU vs software capture (AC-15 measured experiment; decision)

HyperFrames' default `auto` probed the laptop's AMD Radeon 610M and captured with the GPU. a-day-out, 2 workers, cold,
two runs each, all four with byte-identical compositions:

| run | capture | wall | capture phase | tree CPU | film |
|---|---|---|---|---|---|
| gpu-a | GPU | 278.9 s | 143.4 s | 919 s | `7837b35c` |
| gpu-b | GPU | 256.0 s | 131.4 s | 876 s | `3030cce5` |
| sw-a | software | 297.5 s | 163.7 s | 1357 s | `feaa9bad` |
| sw-b | software | 264.4 s | 145.2 s | 1192 s | `feaa9bad` |

Frame comparison (streamed, `evidence/A7-det-compare.py`): GPU runs differed in 213/1149 and 209/969 frames (max |d| 61,
up to 11078 pixels > 8 in a frame); software runs were identical files. Borderline mouth metrics moved across the
threshold between GPU runs. Decision (`1fce604`): software capture is the default, GPU is opt-in
(`PRODUCER_BROWSER_GPU_MODE=hardware|auto`), and the mode is part of the render cache key (render stage version 4).
Cost: ~+35 % capture CPU; wall +8..19 s per 1-minute film at equal workers. Confirmation run `swdef-1min` (`1fce604`,
3 workers, no override): film `feaa9bad` again, verify PASS: same film with 2 and 3 workers, three separate productions.

Encoder note: the film is reproducible on one machine; across machines x264's thread count follows the CPU count, so
bytes can differ (content oracles still apply).

## 7. Speed changes

| change | commit | measured effect (n=1) | output |
|---|---|---|---|
| bounded memory + worker cap | `bb8f876` | a-day-out cold 281 -> 262 s; tree peak 7.9 -> 5.8 GB; min free RAM 33 MB -> 1.9 GB | correct |
| explicit `--workers` (no calibration) + prepare ahead | `b1101ad` | 5-minute cold 1407.5 -> 1020.6 s (start-up 286 -> 137 s; ~290 s of speech/compile hidden); warm 167 -> 146 s | correct (NEW-A7-01 fix included) |
| concurrent verification | `242cb80` | a-day-out re-verify 30.9 -> 19.7 s; 2-minute verify 34.7 s vs ~73 s sum of its sub-stages | same verdicts; see note |
| static-frame dedup off | `29dbebb` | dense scene 117.1 -> 107.9 s, workers ready at ~8.4 s instead of 12.6/19.7 s; 2-minute cold 561.6 -> 506.2 s (start-up 55.4 -> 32.6 s) | **identical film** `b4b3b5aa` |
| memory model (700 MB/worker) | `d2dc068` | 2-minute cold 506.2 -> 340.1 s, 3 workers on every scene (free RAM at start 5.3 vs 3.4 GB: confounded) | **identical film** `b4b3b5aa` |
| 800 MB/worker | `6f4ec68` | safety correction after the dense-scene 3.47 GB peak; at ~4.5 GB free it chooses 2 workers again (3 from 4.6 GB) | not re-benchmarked |

Verify note: the report is identical except three DOM motion distances in the third decimal (1.894 vs 1.893 px). This
variation is pre-existing (the serial code differs from its own earlier report the same way): probe.js rounds layout
boxes to 0.01 px at a rounding edge. Overlapping the visual check with the full-film decode was measured and rejected
(visual 11.6 -> 14.3 s).

Rejected / not available: more capture workers than free RAM allows (stopped by the guard); limiting the x264 encoder's
threads (hard-coded in HyperFrames; would also change output); JPEG/lower-quality capture or fewer frames (forbidden).

All runs:

| label | commit | fixture | cold wall | warm wall | tree peak | min free | verify | film |
|---|---|---|---|---|---|---|---|---|
| base-1min | 6e01734 | a-day-out | 281.2 | 38.4 | 7920 | 33 | PASS | 02e03c95 |
| fix-1min | bb8f876 | a-day-out | 262.3 | 36.3 | 5802 | 1942 | PASS | 7b25ac82 |
| speed1-1min | b1101ad | a-day-out | 247.3 | 37.9 | 4580 | 860 | PASS | 14e73520 |
| swdef-1min | 1fce604 | a-day-out | 247.9 | 34.6 | 4499 | 2667 | PASS | feaa9bad |
| fix-5min | bb8f876 | longform-5min | 1407.5 | 167.1 | 5640 | 602 | FAIL (NEW-A7-01) | 48422402 |
| speed1-5min | b1101ad | longform-5min | 1020.6 | 145.7 | 4999 | 641 | FAIL (lip-sync, §8) | 2796a27c |
| v2-2min | 431b8e0 | longform-2min | 561.6 | 42.9 | 3014 | 1816 | FAIL (§8) | b4b3b5aa |
| v3-2min | 29dbebb | longform-2min | 506.2 | 41.2 | 3368 | 1783 | FAIL (§8) | b4b3b5aa |
| v4-2min | d2dc068 | longform-2min | 340.1 | 36.4 | 4620 | 1734 | FAIL (§8) | b4b3b5aa |

(seconds, MB). Pre-`1fce604` films were GPU-captured and differ run to run; equivalence across those rows is by verify
verdicts and audio margins, not bytes. The speed claims with proven equal output are the last three rows.

## 8. Lip-sync verification on the long fixtures (open; owner priority after A7)

a-day-out passes every check. The scalable fixtures fail only lip-sync checks:

- **Cues, 2/91 lines** (5-minute film, s11-chat dr_lee: "The bakery fits in my backpack.", "My new bicycle fits in my
  backpack."): cues fit the audio better displaced beyond +-0.15 s (phi 0.57 vs 0.50 and 0.63 vs 0.52 in place). The
  problem message printed the overall peak lag (+0.10 s, inside the window) instead of the far lag: fixed (`431b8e0`,
  `best_far_lag_s`; verdict logic unchanged). Experiment: regenerating all 91 lines' cues with upstream `cues.py`
  reproduced production exactly (91/91), and passing the line text to Rhubarb (`--dialog`, which the upstream compiler
  does not use) gave the same 89/91 passing and the same two failures (mean phi 0.807 -> 0.808): no change adopted.
- **Mouth, NEW-A7-03** (s02-dense dr_lee "That old clock is faster than it looks.", r = 0.795 < 0.8 reproducibly under
  software capture; 0.80 under GPU): identical rig states measure differently (open 0.36: 8.4 vs 13.7 grey levels) and a
  closed mouth reads 8.2 late in the line, while the speaker gestures and leans (face width 211 -> 226 px). Frames
  inspected: the mouth visibly follows the speech; classified as an oracle confound, not a lip-sync defect.
  Attempted repair, measured and rejected: choosing closed-mouth references only among rest-pose frames (low pucker
  `chum`) made 5 of 104 lines on three films flip PASS -> FAIL and this line worse (r 0.80 -> 0.63). Reverted; the
  oracle is unchanged.
- **Mouth contrast** (5-minute film, s12-dense sam: 4.58 < 5.0 grey levels): not analysed further (outside the 2-minute
  fixture).

Thresholds were not changed. These lines are why the 2- and 5-minute films do not publish; they are the first work item
of the next milestone (STATE.md, "A8 starting brief").

## 9. Tests and commands

- Unit: `.venv/Scripts/python.exe -m pytest -q` -> 322 passed, 10 skipped (local, `ea1d123`; one model test moved to the integration suite). New in A7: test_perf.py,
  test_bench_fixtures.py, test_audio_bounded.py, test_bounded_crops.py (incl. Unicode paths: Greek, accents, CJK,
  spaces), voices-without-model and real-model tests, silent-part length, oversubscription grid, GPU mode and dedup
  defaults, far-lag message.
- Benchmarks: `. .\scripts\env.ps1; python scripts\bench\bench.py produce <screenplay> --label L --repeats 1 [--keep]`.
- CI (PR #7): run 46504947184 on `3a92d0e` failed at the unit stage: the ubuntu job's apt FFmpeg (< 9.1, below the
  production minimum) keeps AAC end padding when decoding (+448..768 samples), and a real-model unit test skipped on
  Windows. Fixed in `ea1d123` (exact length on FFmpeg >= 9.1, at least exact and < one AAC frame more on older ones;
  the voice test moved to the integration suite). Run 46505872292 on `ea1d123`: 6/6 jobs success; unit 332 tests
  (ubuntu 317 passed / 15 skipped, windows 322 / 10, 0 failed, skips allowed by the accounting step); real E2E 7/7,
  0 skips, on windows-2022 and ubuntu-24.04; offline enforced (ubuntu) 1/1; Windows monitoring 1/1.

## 10. Gate G7 assessment

- Bounded memory supported by code and measured workload: verifier audio flat in film length, crops per scene, render
  workers capped by free RAM with a measured model, process RSS flat across 12 scenes.
- No correctness regression: unit suite; AC-14 equivalence on real films and negative controls; same film bytes across
  the speed changes `29dbebb`, `d2dc068`; one real defect found and fixed (NEW-A7-01).
- Baseline and candidate benchmark report: this document (n=1 by owner decision; machine CPU and usable RAM recorded).
- Speedup claims with equivalent workload: the 2-minute rows (identical film) and the a-day-out software runs; earlier
  rows compare GPU-captured, run-to-run-varying films and are reported, not claimed as like-for-like.
- Independent validation: CI 46505872292 on `ea1d123` (fresh Linux and Windows runners, real cold+warm E2E incl. A4/A5
  negative controls): all green. **G7: PASS** (pending the owner's merge decision).
- Not claimed: performance on other machines, 10/30-minute production (A8).
