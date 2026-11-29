# A2 evidence: content-addressed inputs, cache integrity, dependency identity

- Branch `campaign-a/a2-cache-integrity`, stacked on A1 (`5f6ea34`). Environment as in A1 (Windows 11, Py 3.11.9,
  FFmpeg 9.1, hyperframes@0.9.52, character-skill-build `59e01db2` clean, Kokoro v1.0).
- Level: **Observed** locally. CI results are appended below once the run completes.

## Reproduced at the A1 head (`docs/campaign-a/evidence/A2-repro.py`)

| Finding | Reproduction (all REPRODUCED) |
|---|---|
| AC-02 | Background image bytes changed (same size and mtime): compile-key input unchanged. The relative path was also unresolvable from the relocated build scene.json. |
| AC-05a | `sha256_file` memo keyed on (path, mtime, size) returned the stale digest after a same-size, same-mtime rewrite |
| AC-05b | `media_ok` accepted an MP4 truncated to half its size (header-only trust) |
| AC-06 | `Producer(force=True)` speech engine had no force flag, so speech was always read from cache |
| AC-04 | Compile key = {scene, git HEAD, engine}; no content fingerprint, so a dirty fork was invisible (static, confirmed) |
| AC-11 | Speech key rounded speed to 3 decimals: 1.0 and 1.0004 collided |

Also observed while fixing: **the renderer writes work files into the composition folder**. v0.1 trusted the
compile stamp anyway. With per-file digests that pollution became visible (warm run recompiled), so rendering
now uses a disposable copy.

## Repairs

- `assets.py`: resolve, confine (after symlink/junction resolution), reject URLs, reserved names and
  non-images; copy by value into `assets/<sha16>-<name>`; the key includes the asset digests.
  Audio assets are rejected until A4.
- `provenance.py`: character-skill-build content fingerprint (compiler, cue tools, browser runner, bundle,
  vendored GSAP, configs) plus dirty/untracked list; FFmpeg version and configuration; browser digest;
  Rhubarb; Node; HyperFrames; TTS runtime. Strict policy by default; `--dev` records the fingerprints and
  marks the film not release-qualified.
- `cache.py`: full 64-hex keys and records written last; hits need the same key, schema, size, SHA-256 and
  probed metadata; corrupt entries are quarantined. Publication requires a full decode and the expected
  streams/size/fps (media) or a consistent header, finite and non-silent samples (WAV).
- `tts.py`: validated speech store, exact-speed key including the runtime identity, `force` bypass.
- `pipeline.py`: stage versions, unique temp names, validated publication, composition per-file digests,
  disposable render copy, `--force` at every stage, manifest `provenance`, `release_qualified`,
  `cache_events`, `assets`.

## Local results (Windows 11, A2 working tree)

| Command | Result |
|---|---|
| `pytest -q` | 128 passed, 1 skipped (opt-in E2E); 30 new A2 tests + 3 audio-rejection tests |
| `AETHER_REQUIRE_E2E=1 pytest tests/test_integration.py` | **2 passed in 290 s** (real Kokoro, compiler, HyperFrames, FFmpeg) |

`test_selective_rebuild_corruption_recovery_and_force` (real toolchain, two scenes, only scene `b` uses `bg.png`):

1. Cold: all stages built.
2. `bg.png` bytes changed with the same size and mtime: scene `hello` fully reused; scene `b` recompiled and
   re-rendered; 0 lines re-synthesized; the asset SHA-256 in the manifest changed.
3. Unrelated file added beside the screenplay: every stage reused.
4. One byte flipped in a cached render: quarantined (`cache_events`), that render redone, compile and the
   other scene reused, film verified.
5. `force=True`: no stage reused; 4/4 lines re-synthesized; `release_qualified: true`.

## INV-05: v0.1 reference film through the A2 pipeline (local, observed)

`aether produce examples/films/a-day-out.screenplay.json --out outputs/a2-a-day-out`: every key changed, so
this was a full real render. Result: 69.8 s, 13 lines, 9/9 checks PASS, `release_qualified: true`,
character-skill-build `59e01db29626` with `dirty: []`, 308 s wall.

## CI on c52b01d (run 46295370951), observed

| Job | Result |
|---|---|
| unit windows-2022 | 133 tests: 131 passed, 2 allowed skips (opt-in E2E); FFmpeg present, so the media-integrity tests ran |
| unit ubuntu-24.04 | 133 tests: 127 passed, 6 allowed skips (2 opt-in E2E + 4 Windows-only shim) |
| e2e windows-2022 | **2/2 passed, 0 skipped**; cold manifest: 2 lines synthesized, release_qualified, FFmpeg 9.1 essentials |
| e2e ubuntu-24.04 | **2/2 passed, 0 skipped**; cold manifest: 2 lines synthesized, release_qualified, FFmpeg 6.1.1 |

G2: **PASS** on c52b01d. Residual for later milestones: the HyperFrames npm transitive lock and verified
offline provisioning (A6), concurrency/locking of the same keys (A3), and the browser identity on Linux, which
hashes the `google-chrome` launcher rather than the binary (A6 doctor).
