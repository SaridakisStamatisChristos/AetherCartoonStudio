# A9 — Adversarial release qualification (2026-12-01 / 2026-12-02)

Branch `campaign-a/a9-release-qualification` from main `c86acfa` (A8 merge). Machine: local Windows 11, Ryzen 9 7845HX,
Python 3.11.9, Node 22.17.0, FFmpeg 9.1 (project-local), HyperFrames 0.9.52 (locked), Rhubarb 1.14.0. Runs are n=1
(owner rule). Films used for renders and re-verification: 1 minute or less (owner rule; a-day-out is 70 s and was
accepted as a calibration film in A8).

## 0. Owner decisions taken at the start (asked once, 2026-12-01)

| Question | Decision |
|---|---|
| Independent G9 reviewer | a fresh agent session (no shared context), read-only |
| Windows offline production | documented as **unsupported** for certification; Linux x86-64 is the enforced boundary |
| G9 long-form evidence | films of 1 minute or less; no claim for longer films |
| Dependency scan | pip-audit + pip-licenses in a separate tool venv, npm audit; online advisory lookups allowed |

## 1. Main CI on the A8 merge commit `c86acfa`: NEW-A9-01

Run 46749050546: 5/6 jobs green; **"offline monitoring only (windows-2022)" FAILED**. The film verified PASS (every
check), but `scripts/offline_probe.ps1` exited 2: `ffmpeg[4084] -> 34.54.185.247:443` plus a wildcard UDP socket of
the same PID, whose command line was already empty at report time. The same code passed in the PR runs 46732823391 and
46732839948 and in the handoff run 46749327728 (`dabc6b6`).

- **Cause (logical counterexample, reproduced on synthetic data):** the A6 monitor kept every PID it had ever seen in
  `$watched` and queried sockets for all of them on every later sample. Windows reuses PIDs. Once the pipeline's
  ffmpeg had exited, an unrelated process with the same PID was reported under ffmpeg's name.
  `docs/campaign-a/evidence/A9-repro-offline-attrib.ps1` runs the verbatim A6 loop on two synthetic snapshots and
  prints `A6 logic reports: ffmpeg[4084] -> 34.54.185.247:443`. The CI incident itself is not reproducible on
  demand (PID reuse timing), so "unrelated process" is the most likely explanation, not a proof.
- **Repair (`621cd06`):** `scripts/offline_attrib.ps1`: per sample, sockets are attributed only to LIVE members of
  the job's tree, identified by PID + creation time and re-checked after the socket query. A pre-existing PID is
  excluded only if its creation time is unchanged, and a "child" older than its parent is rejected.
  `tests/test_offline_attrib.py` (5 tests: exited-PID reuse, reuse between snapshot and query, positive control:
  a live grandchild's external connection is still reported, pre-existing / stale-parent cases, static guard).
  Passing on Windows PowerShell 5.1 and pwsh 7 locally.
- Monitoring stays monitoring: Windows offline production is unsupported for certification (owner decision).

## 2. NEW-A8-05: motion false FAIL for a thin limb swing (`d1a4e11`)

**Reproduced at `dabc6b6`** on the kept film `reports/a8/ops1/out/longform-a8-1min/failed/20261201-190153-172020-f556e4`:
only `motion` fails (s01-narrated sam: peak 3.145, mean 1.703 < 1.9, rho -0.06). The moved pairs measured 0.65-3.1 grey
levels on the whole-body crop while the DOM pose changed by up to 78 (right arm `batR`/`cangR`).

**Repair: limb-level measurement.** `probe.js` reports each person rig's limb group boxes (`limbs`: armL/armR = the
`batL`/`batR` groups incl. forearm and hand, legL/legR = `chanL`/`chanR`). When one limb's own channels (arm: batX,
cangX, vungX; leg: duiX, ongX, nhacX) change by >= POSE_EPS (10), the rendered change is also measured on that limb's
box (union of both frames). The pair counts the larger of body and limb change. Thresholds unchanged.

Calibration harness `docs/campaign-a/evidence/A9-motion-limb.py` (read-only, kept films): positives = the 7 A5 films
(A8 renders) + 10 kept 1-minute A8 fixture generations (7 published, 3 failed by NEW-A8-05 only) + the A8 SFX
1-minute film; negatives = `frozen` and `frozen_pan` of the 8 A8 calibration films (`reports/a8/negs3/mut`).

| Version | Positives PASS (characters) | Negatives FAIL | Verdict |
|---|---|---|---|
| body only (A4-A8) | 100/103 (3 sam false FAILs) | 66/66 | baseline |
| limb crop, own scale, free +-6 px search | 103/103 | **60/66** (6 frozen_pan pass) | rejected |
| limb crop at the body's downscale | 103/103 (quick set) | 4 frozen_pan pass (quick set) | rejected |
| + body's integer shift +-1 | identical numbers to the previous row | 4 pass | rejected |
| **+ body's camera shift refined to 1/4 analysis px, applied to the limb** | **103/103** | **66/66** | **adopted** |

Why the intermediate versions failed: the `frozen_pan` mutant pans a still frame by 20 % of the width over the film.
On a short film that is ~19 px per sample pair, a fractional number of analysis pixels. On a small, sharp-edged limb
crop the sub-pixel residue of an integer alignment reached 4-28 grey levels. The camera shift is now estimated on the
body crop (quarter-pixel refinement, symmetric bilinear interpolation) and applied exactly to the limb crop.

Separation with the adopted measurement (characters, `reports/a9/limb-cal-final.json`): the **mean** separates the
sets (negatives <= 1.597, positives >= 3.455; threshold 1.9). The peak alone no longer does (negatives up to 3.735,
positives >= 3.968). 64/66 negatives fail on the peak (< 2.1); the other 2 (a-day-out `frozen_pan`, sam in `clinic`)
fail on the mean (1.59) and rank correlation (0.05-0.06). No positive needs the rank-correlation alternative. Only flips
between body and limb: the three sam false FAILs. Disclosed limitation: calibrated on the same kept films that
motivated the change (not blind), n=1.

Regressions: `test_motion_thin_limb_swing_is_measured_on_the_limb` (body-only measurement FAILs the synthetic thin
arm, limb PASSes, frozen and frozen-pan FAIL), `test_limb_change_uses_the_bodys_subpixel_camera_shift`.

A4 negative controls (166) at the A9 oracle: section 4.

## 3. Targeted mutation (`369d2d3`; tool `docs/campaign-a/evidence/A9-mutation.py`, operators `tests/a9_mutants.py`)

Each operator replaces one production behaviour at run time, in pytest and in every child Python process (marker per
process: 10 per run). The full unit suite runs once per operator; the null control (machinery loaded, no mutation)
must pass.

First run (381 unit tests, code `d1a4e11` + tooling): **13 detected, 3 survived, 0 invalid, 0 timeout**; null control
passes.

| Operator | Family | First run | Detecting tests (examples) |
|---|---|---|---|
| cache_omit_voice | cache input omission | detected | test_cache_key_depends_on_voice_and_text |
| cache_omit_assets | cache input omission | **survived** -> detected | new: test_compile_key_depends_on_asset_bytes_and_speech |
| cache_omit_tts_identity | cache input omission | detected | test_speed_precision_and_runtime_identity_in_key |
| lock_bypass | lock bypass | detected | test_lock_serializes_processes_and_reports_holder (+6) |
| false_success_status | false success | detected | test_report_is_unverified_without_probe_and_never_published |
| false_success_cli | false success | **survived** -> detected | new: test_verify_cli_exit_code_follows_the_report |
| stale_cache_no_digest | stale artifacts | detected | test_cache_hit_requires_matching_digest_and_quarantines_corruption (+6) |
| stale_pointer | stale artifacts | detected | test_publication_pointer_failed_and_unverified_never_replace_current |
| timestamp_srt_shift | timestamp shifts | detected | test_srt_counterexamples (7) |
| timestamp_audio_shift | timestamp shifts | **survived** -> detected | new: test_normalize_keeps_audio_in_sync_with_video |
| missing_audio | missing audio | detected | test_silent_part_audio_is_exactly_as_long_as_its_video (4) |
| wrong_actor | wrong actor | detected | test_recurring_character_same_rig_and_voice (+2) |
| suppressed_check_failure | suppressed verifier failure | detected (1 test) | test_truncated_film_fails_frames_and_duration |
| suppressed_dialogue_failure | suppressed verifier failure | detected | test_audio_counterexamples_fail (5) |
| offline_env_dropped | offline network attempt | detected | test_offline_env_blocks_proxies |
| offline_audit_blind | offline network attempt | detected | test_offline_audit (20) |

The three survivors violated required invariants (composition cache correctness, CLI exit contract, A/V sync), so
each got a regression test (`369d2d3`); re-run: 3/3 detected, null control passes (384 tests). `cache_omit_assets`
needed a small refactor (`pipeline.compile_key`, same inputs, same hash). Final run at the candidate SHA: section 6.

## 4. A4 negative controls at the A9 oracle

`docs/campaign-a/evidence/A4-calibrate.py reports/a9/negs <8 films>` at code `369d2d3` (the A9 oracle), exit 0,
films: the 7 A5 films (A8 renders) + the 1-minute A8 SFX fixture (`reports/a7/work/a8-sfx-1min/.../ef3e01`).

- **Negatives: 166, of which 164 fail every intended check**; the other 2 are the backend-relabel mutants of the
  dialogue-free film (no cue files, nothing to mislabel: not applicable, as in A5-A8). Identical to A8 (`b3b231f`).
- All 16 `frozen` / `frozen_pan` controls fail `motion` (and `mouth` on films with dialogue) with the limb measurement.
- Positives: all PASS except phonemes-sp (`cues` only: the spectral "Yes!" line, NEW-A5-04, a true cue failure kept in
  the fixture).

## 5. Threat model, dependency and licence scans, compatibility

- Threat model: [docs/SECURITY.md](../../SECURITY.md) (trusted local input, path escape, asset execution, secrets,
  privacy, supply chain, residual risks SEC-1..6). New P2 findings: SEC-2 Python dependencies not hash-pinned; SEC-3
  absolute local paths (user name) in `manifest.json` / `verify.json` (film, SRT and scene evidence carry none,
  checked); SEC-5 dev-only pytest advisory.
- Scans: pip-audit 2.9.0: runtime pins 0 known vulnerabilities; dev pins 1 (pytest 8.4.2, PYSEC-2026-1845 /
  CVE-2025-71176, multi-user UNIX tmp dirs, fixed in 9.0.3). `npm audit --package-lock-only` (npm 10.9.2) on the
  locked HyperFrames graph: 126 packages, 0 vulnerabilities. pip-licenses 5.0.0 `--from=mixed` (22 distributions) and
  `scripts/license_inventory.py`: no change to docs/LICENSES.md (regenerated, zero diff). GPL-3.0+ components and the
  six owner licence questions remain open. pip-licenses 5.0.0 does not read `License-Expression` metadata (13
  UNKNOWN entries resolved from that field by hand: all permissive).
- Compatibility: all 8 tracked screenplays parse; the v0.1 (`6175e18`) `hello` and `a-day-out` screenplays and
  library are byte-identical today and parse. Manifest schema 4 unchanged since A5; A8 added fields only. v0.1-A3
  manifests (schema < 3) verify as UNVERIFIED (never PASS; test_legacy_manifest_is_not_verifiable). An A7-era
  generation (`reports/a7/work/smoke-hello/.../4c82f1`, produced 2026-11-30, schema 4 without the A8 fields)
  re-verifies **PASS** with the A9 verifier (every check; `sfx` NOT_APPLICABLE). README: verification paragraph now names the sfx check; limits updated
  (offline platform boundary, platforms, 1-minute qualification, trusted input, SECURITY.md).

## 6. Candidate freeze and gate runs

**Section 6 describes the first candidate `e61cb28`; the final candidate is `9b38e9b` (section 6b).** Later commits on the branch change only documentation and STATE. Dependency set
(unchanged throughout A9): `aether.lock.json` sha256 `b96b762f2f24…`, `requirements.txt` `c29f9aff1a40…`,
`requirements-dev.txt` `dbc5bec52d1d…`, `packaging/hyperframes/package-lock.json` `44d153b0f481…`;
character-skill-build `59e01db` and HyperFrames source `da8c087` (clean, unmodified); `aether doctor` strict PASS
(snapshot `reports/a9/doctor-3c73f54.json`: FFmpeg 9.1, HyperFrames 0.9.52 tree re-hashed, chrome-headless-shell
152.0.7977.30, Rhubarb 1.14.0, Kokoro model and voices sha256).

**NEW-A9-02, found by the gate runs.** The first 1-minute benchmark at `3c73f54` failed at the first compile
(`scene: no such file: reports9\work\...\scene.json`). `bench.py --work` was relative, so the engine's
`AETHER_BUILD` / `AETHER_CACHE` / `AETHER_OUTPUT` roots were relative, and the upstream compiler, running in another
working directory, got a relative path. Reproduced independently of the harness:
`produce examples/films/hello.screenplay.json --dry-run --offline` with relative roots -> exit 1. Repaired in
`e61cb28` (Settings makes every root absolute; regression `test_relative_root_settings_are_made_absolute`); the same
command then exits 0. This is the only code change after the `3c73f54` gate runs. Rerun after it: unit suite, both CI
runs, the mutation run, the 1-minute fixture. The 23-minute local E2E run (`3c73f54`) was not repeated. Justification:
the change only normalizes configured paths, and the same E2E tests ran in CI on `e61cb28` on both OS.

| Gate run | Revision | Result |
|---|---|---|
| Local unit suite (Windows) | `e61cb28` | 374 passed, 11 skipped (8 real E2E + 1 offline monitoring gated by AETHER_INTEGRATION, 1 Linux-only namespace test, 1 POSIX installer test), 0 failed |
| Local real E2E + offline monitoring (`AETHER_INTEGRATION=1 AETHER_REQUIRE_E2E=1`) | `3c73f54` | 9 passed, 1 skipped (Linux network-namespace test, platform boundary), 23 min 44 s |
| CI push run 46777908129 | `e61cb28` | 6/6 jobs success |
| CI fresh-provisioning dispatch (`fresh=true`: no caches; the Kokoro model downloaded and SHA-256 verified on every job, the cache step skipped) | `3c73f54` | run 46770771692: 6/6; unit 373/11 skips (windows), 368/16 (ubuntu), 0 failed; real E2E 8/8 both OS, 0 skips; offline enforced 1/1 (ubuntu), monitoring 1/1 (windows) |
| CI fresh-provisioning dispatch | `e61cb28` / `2c06f45` | 46825026649 cancelled by a docs-only push to the same ref (author error: CI concurrency cancels in-progress runs per ref); 46826581263 cancelled on purpose once the review fix superseded the candidate. Neither counts |
| Targeted mutation, full unit suite (385 tests) | `e61cb28` | **16 detected, 0 survived, 0 invalid, 0 timeout**; null control passes |
| 1-minute A8 fixture, offline, `bench.py produce ... --repeats 1 --keep` | `e61cb28` | cold exit 0 **PASS** (every check incl. sfx and motion), 393.6 s wall, 1289 s tree CPU, 2948 MB peak tree RSS, 3.0 GB free RAM at start; warm exit 0 **PASS**, 27.7 s; films byte-identical (`5bb045252049…`) and identical to the A8 run of the same fixture |
| A4 negative controls (166) | `369d2d3` (oracle code unchanged since) | 164/166 fail every intended check, 2 N/A (section 4) |

Observations: the 1-minute fixture's audio_mix worst margin is 2.2 dB (PASS). The film is byte-identical to A8's, so
this margin is a property of the SFX fixture, not an A9 change; it is thin and is reported, not hidden.
No hidden skips: every skip above is a documented platform/integration gate, and CI enforces 0 skips on the E2E and
offline jobs (`check_junit --no-skips`).


### 6b. Final candidate `9b38e9b` (after the independent review fix, section 7)

The only code change after `e61cb28`: `aethercartoon/avvisual.py` (an unmeasurable limb crop returns NaN and the pair
keeps the body value) plus its regression test. Re-run after it:

| Gate run | Revision | Result |
|---|---|---|
| Local unit suite (Windows) | `9b38e9b` | 375 passed, 11 skipped (documented gates), 0 failed |
| **CI fresh-provisioning dispatch 46827418622** (no caches; 0 cache restores in every job log) | `9b38e9b` | **6/6 success**: unit 375/11 skips (windows), 370/16 (ubuntu), 0 failed; real E2E cold+warm 8/8 on both OS, 0 skips; offline isolation enforced 1/1 (ubuntu); monitoring 1/1 (windows) |
| CI push run 46827407735 | `9b38e9b` | cancelled by the dispatch run on the same ref (same jobs; the dispatch run is a superset: no caches) |
| Motion calibration (`A9-motion-limb.py`, 34 films) | `9b38e9b` | positives 103/103 PASS, negatives 66/66 FAIL, flips only the 3 sam false FAILs. Three characters' limb statistics changed vs `e61cb28` (a-day-out `cafe` mia, where limb crops are a few analysis pixels): positives' means 32.3 -> 30.9 and 33.0 -> 31.5 (PASS), the frozen_pan negative's rho 0.043 -> 0.027 (FAIL). Verdicts identical |
| Targeted mutation, full unit suite (386 tests) | `9b38e9b` | **16 detected, 0 survived, 0 invalid, 0 timeout**; null control passes |
| 1-minute A8 fixture, offline, cold + warm | `9b38e9b` | cold exit 0 **PASS** (every check), 397.4 s wall, 1309 s tree CPU, 2907 MB peak, 1.4 GB free RAM at start; warm exit 0 **PASS**, 44.2 s; film `5bb045252049…` (identical to A8 and to `e61cb28`); audio_mix worst margin 2.2 dB |

Not re-run at `9b38e9b`, with justification: the A4 negative controls (`369d2d3`; the fix only removes non-finite limb
values; the motion-relevant controls, all 16 frozen/frozen_pan, were re-run in the calibration row above) and the local
23-minute E2E (`3c73f54`; the same E2E tests passed in CI at `9b38e9b` on both OS).

## 7. Independent review

Reviewer: a fresh agent session with no shared context, read-only (owner decision), 2026-12-02. It checked the A9 diff,
the raw local reports, `gh` CI data and SECURITY.md against the code, and ran the unit suite once (374 passed, 11
skipped). **Verdict on `e61cb28`: PASS WITH FINDINGS.** Confirmed: compile_key hashes the same inputs as `c86acfa`;
thresholds byte-identical to `c86acfa`; 66/66 frozen negatives fail and 103/103 positives pass in the calibration;
A4 controls 164/166 with the 2 exceptions as described; the mutation patches reach every call site (16/16 detected);
the regression tests are not tautologies; the CI claims match the run data; the fresh input does not disable the cache
on push runs; there are no hidden skips, no weakened assertions, no `continue-on-error`, and no fork changes.
UNVERIFIED by the reviewer: the absolute-path privacy note. The author checked it (section 5), but nobody independent did.

Findings and resolution:

| Severity | Finding | Resolution |
|---|---|---|
| **P1** | Limb crop with no overlap at the body's camera shift -> `inf` -> `max(body, inf)` -> a frozen film could PASS motion (fail-open; reproduced by the reviewer with `_pair_change(a[:, :12], a[:, :12], 2, (0, 4))`). Not hit by the calibration set | **Repaired in `9b38e9b`**: NaN = not measured, pair keeps the body value; regression `test_unmeasurable_limb_crop_never_counts_as_motion` (failed with inf before the fix) |
| P2 | Limb crop smaller than the body's downscale -> empty array -> verify crash | Repaired in `9b38e9b` (same test) |
| P2 | Windows monitor drops a socket whose process exits between the socket query and the identity re-check (the A6 monitor would have reported it) | Documented in docs/OFFLINE.md (monitoring stays unsupported for certification) |
| P2 | Invalid escape in a test docstring (CI warning) | Repaired in `9b38e9b` |
| - | Peak separation lost with limb crops (negatives up to 3.735 > 2.1): negatives rejected mainly by the mean | Already disclosed (section 2); thresholds unchanged |

Re-check of `9b38e9b` by the same reviewer: **PASS.** The P1/P2 fixes are correct and complete. No other path lets an
inf/NaN value become a PASS: the body value is finite for any crop `_clip_box` allows, and NaN no longer reaches
`rendered`, the mean, rho or `round()`. The new test reproduces the reviewer's case. The section 6b claims match CI
run 46827418622 (6/6, counts as stated, no cache restores; the `fresh` input itself is not visible through the API),
the calibration, mutation and benchmark files (benchmark metadata: git `9b38e9b`, not dirty). Section 7 is accurate.
Remaining P3 notes (not blocking): no test exercises the `isfinite` filter inside `check_motion`; thin-body edge cases
from A4 (a "mean of empty slice" warning, a possible crash for a body crop narrower than its downscale) never
produce a PASS.

**Scope note (raised by the reviewer):** the "1-minute" A8 fixture film is **66.1 s** and a-day-out is 70 s. Both
were accepted by the owner as the 1-minute calibration films in A8. "Films of 1 minute or less" in this report means
these fixtures, roughly 1 minute and at most 70 s. No claim is made beyond that.

