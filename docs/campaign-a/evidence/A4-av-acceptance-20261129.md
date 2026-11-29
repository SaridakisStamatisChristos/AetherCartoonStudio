# A4: independent audiovisual acceptance. Evidence (2026-11-29)

**Scope:** AC-07, AC-08, AC-09, AC-13 and AC-16, plus the new findings NEW-A4-01…04. Base: `main` 5170318 (+ checkpoint
bc77a06). Branch `campaign-a/a4-av-acceptance`. The candidate SHA and the CI run are recorded in the PR and in
STATE.md; this file records **local** observations only.

**Environment (local):** Windows 11, Python 3.11.9, Node 22.17.0, FFmpeg 9.1 (gyan.dev full build),
Chrome 158.0.8127.37, HyperFrames CLI 0.9.52, character-skill-build `59e01db` (clean, unmodified),
Kokoro ONNX on the CPU.

## 1. Reproduction on unmodified main (before any change)

| Finding | Reproducer | Observed on baseline |
|---|---|---|
| AC-08 unrelated audio | `A4-repro-verifier.py`: film audio replaced by a 440 Hz tone gated to the subtitle windows | verdict **PASS** |
| AC-13 SRT end times | same script: every SRT end time +2 s | verdict **PASS** |
| AC-07 cues without rendered mouth | same script: one frozen frame + slow pan (mouths never move) | verdict **PASS** (lipsync and animation PASS) |
| AC-16 duration from rendered parts | `A4-repro-ac16.py`: valid 8.0 s cut of the 9.0 s render published through the real CacheStore | film **published as verified**, `expected_duration` 8.0 vs authored 9.0 |
| AC-09 dialogue-free film | `tests/fixtures/a4/silent.screenplay.json` | valid film **rejected** (speech, lipsync FAIL) |
| NEW-A4-01 | `tests/fixtures/a4/acceptance.screenplay.json` (a `together` turn) | SRT entries out of start order (4.78 s after 5.18 s) |
| NEW-A4-02 | same | v0.1 `silence` built a "gap" across overlapping lines: false FAIL |

## 2. Findings that came up during A4

- **NEW-A4-03**, found by the new frame oracle. The normalize stage dropped the last frame of dialogue-free
  scenes: the added silence was `-t {duration:.3f}`, 2.208333 s was rounded *down* to 2.208, and `-shortest`
  then cut frame 53 (render 53 → part 52). The old verifier could not see this, because its expectation was
  the truncated part itself. Fix: the silence outlasts the video. The normalize stage version went from 3 to 4,
  so old truncated parts are not reused. Regression: `test_normalize_keeps_last_frame_of_silent_scene`.
- **NEW-A4-04**, found on the a-day-out holdout:
  - The compiler writes the host id `dr-lee` for the cast name `dr_lee`. Mapped back unambiguously, since cast
    names cannot contain `-`.
  - The mouth ROI had a fixed size, while the camera pushes in during lines (face box 257 → 470 px), so a
    zoom looked like mouth movement. The ROI is now face-relative and every crop is resampled to one size.
  - Regressions: `test_mouth_follows_through_camera_zoom`, `test_probe_host_ids_map_back_to_cast_names`.
  - Before the fix a-day-out had 7 of 11 visible lines below r 0.8 (0.28–0.71); after it, all 11 are ≥ 0.952.
- **Report compatibility:** the `format` check keeps its v0.1 `fps` and `frames` fields. Renaming them broke
  `test_hello_cold_then_warm` locally, and they were restored rather than editing the test.

## 3. Oracles and thresholds

The design is documented in `docs/VERIFICATION.md` (section "Current acceptance checks"). Final thresholds, with
the observed positive and negative extremes:

| Quantity | Threshold | Positives (worst) | Negatives (worst) |
|---|---|---|---|
| dialogue NCC | ≥ 0.90 | 0.99995 (a-day-out) | 0.241 (wrong voice / swapped / gated tone / muted lines) |
| dialogue offset | ≤ 20 ms | 0 ms (all 20 lines) | 120 ms shift: residual −11.9…−16.6 dBFS, and dialogue FAIL |
| audio residual | ≤ max(−50 dBFS, local − 25 dB) | −53.1 dBFS (a-day-out) | added tone −37 dBFS → FAIL on all 4 films |
| cue φ / displacement | φ ≥ 0.45; no lag beyond ±0.15 s better by > 0.05 | φ 0.55–0.85; peak lag ≤ 0.12 s | 0.3 s delayed cues FAIL (hello, acceptance, a-day-out) |
| mouth r / contrast | ≥ 0.8 / ≥ 5 grey levels | 0.837 / 11.9 | 0.667 / 2.17 (frozen, frozen-pan, re-rendered disconnected mouths) |
| motion peak / mean | ≥ 2.4 / ≥ 1.9 grey levels | 2.84 / 2.35 | 1.92 / 1.48 |

**How the thresholds were set:**

- **Calibration set:** hello, a4-acceptance, a4-silent. **Holdout:** a-day-out (1080p/30, camera, dog,
  narrator, fade, 13 lines).
- **Thresholds moved after seeing the holdout.** The cue peak lag went from 0.10 to 0.15 s (Sam's line peaked
  at 0.12 s). The motion rule was rebuilt from per-pair data including a-day-out, because the first rule's
  margins overlapped (frozen-pan 1.52 vs positive 1.80) and a character with two pairs could pass at
  median 0.75.
- **What this means:** a-day-out is therefore *not* a clean holdout for cue lag or motion. It stayed one for
  dialogue, audio residual and mouth: only the ROI geometry was fixed there, the thresholds were not changed.
- **Unseen check:** the fresh CI renders on windows-2022 and ubuntu-24.04 (different codec builds) are the
  independent test of these thresholds.
- **Plateau fix:** the cue rule was also changed from "peak position" to "a displacement must fit clearly
  better". On "Beautiful." φ was 0.585 both at lag 0 and at −0.26 s, and the first rule false-failed the clean
  acceptance render.
- **Thin margins, stated:** mouth (0.837 vs 0.8) and motion (~0.45 grey level each side).

## 4. Final local runs (code as committed in the PR's first commit)

| Run | Command | Result |
|---|---|---|
| Unit | `.venv\Scripts\python.exe -m pytest -q` | **193 passed, 4 skipped** (the opt-in E2E tests), 0 failed |
| Real E2E | `AETHER_REQUIRE_E2E=1 python -m pytest tests/test_integration.py` | **4 tests, 0 skipped**. Run 1: 3 passed, `test_hello_cold_then_warm` failed (report field rename, §2). After the fix it passed alone. CI reruns all 4 on the exact SHA |
| A4 E2E negatives | inside `test_a4_positive_fixtures_and_negative_controls` | **32 / 32** fail the intended checks (hello ×20 incl. real mouth-disconnected re-render + real Kokoro wrong voice; acceptance ×6; silent ×6) |
| Calibration | `A4-calibrate.py` over 4 fresh generations | positives **4 / 4 PASS**; negatives **64 / 64** caught; 0 harness errors |
| Fresh productions | final code, isolated roots | hello, a-day-out, silent: verified and published. acceptance: failed (cue plateau, §3) → re-verified PASS after the rule fix |

**Fresh generation film SHA-256 (first 16 hex):** hello `45d4639946cb622a`, a-day-out `b5f6b9768ca6b46b`,
silent `a96c99e807a5c83c`, acceptance `5b09b252ccec0df2`. Verification wall time: 2.6–5.2 s for short films and
35 s for the 70 s 1080p film, which includes one full decode for frame timing and one for crops.

**INV-05:** a-day-out (v0.1 example) produced from scratch and verified with all 14 checks PASS.

## 5. Not claimed / residual risks

- Speech recognition and word intelligibility: no ASR. Dialogue proves correspondence to the recordings, not
  the words.
- Phoneme-accurate lip sync is A5. The cue/audio φ cannot tell apart short utterances with similar envelopes,
  and the binding check carries that case.
- Music and sound effects stay rejected. A fully static rig shot cannot be produced with the pinned runtime,
  so the N/A path is covered by synthetic tests only.
- Caption pixel legibility is not measured (DOM state only).
- Memory: verification decodes the whole film audio at 16 kHz mono and streams video frames. Long films are A7
  and A8 (AC-14).
- Generations from before A4 re-verify as UNVERIFIED (no source clips or runtime in them).
- A machine without Chrome cannot publish verified films (the visual checks are UNVERIFIED). The production
  path needs Chrome anyway (compiler timing and the renderer).

## 6. CI on the candidate (observed)

Run **46311776308** (pull_request, PR #4) on **94b85b075b3fd0aea50ebc093b56b288d66dd3cf**: 4/4 jobs success.
Counts below are read from the downloaded JUnit artifacts, not from job status alone.

| Job | Tests | Failures | Skips | Notes |
|---|---|---|---|---|
| unit windows-2022 | 197 | 0 | 4 | opt-in E2E (allowed) |
| unit ubuntu-24.04 | 197 | 0 | 8 | opt-in E2E + Windows-only shim tests (allowed) |
| e2e windows-2022 | 4 | 0 | 0 | 815 s; a4 hello/acceptance/silent PASS; negatives 32/32 caught; mouth r min 0.98 |
| e2e ubuntu-24.04 | 4 | 0 | 0 | 524 s; a4 hello/acceptance/silent PASS; negatives 32/32 caught; mouth r min 0.977 |

These are fresh renders on two machines and codec builds that were never used for calibration. All positives
passed and every negative control failed its intended checks on both. **G4: PASS** (tested revision 94b85b0;
later commits on the branch are documentation-only).
