# A3 evidence: concurrency, transactional publication, recovery

- Branch `campaign-a/a3-concurrency`, stacked on A2 (`6d2c9d0`). Environment as in A1/A2.
- Level: **Observed** locally. CI results are appended once the run completes.

## Reproduced at the A2 head (`docs/campaign-a/evidence/A3-repro.py`, real toolchain)

| Finding | Observation |
|---|---|
| INV-04 | `film.mp4` was written to the output folder **before** verification ran (`verify.json` absent at that point) |
| AC-18 | After switching subtitles and poster off, the stale `film.srt` and `film.jpg` stayed next to the new film (manifest `srt: None`) |
| AC-17 | Manifest had absolute local paths (`output.path`, `scenes[].composition`) |
| AC-03 | Composition folder depended only on film/scene id (`build/<film>/<scene>`), so different inputs shared it |
| AC-14 (static) | `run()` buffered all child output in memory and had no timeout or process-tree cleanup |

Found during A3: the CLI `produce` kept a post-hoc verification path (a stale patch that never applied).
The real E2E exposed it, since all three concurrent CLI jobs failed. It is now covered by
`test_cli_produce_verifies_inside_pipeline_and_maps_exit_codes`.

## Repairs

- `locking.py`: OS advisory per-key locks (Windows `msvcrt.locking` on a byte past the holder info;
  POSIX `flock`). Released by the OS when the holder crashes. Bounded waits name the holder. Ordering
  rule: at most one stage lock, plus its own output lock.
- Every stage locks its key and re-checks the cache under the lock. Compositions are content-addressed
  (`build/compositions/<key>`); film objects are cached (`cache/films`).
- `publish.py`: private candidate, then verify, then a directory rename into `generations/<id>`, then an
  atomic `CURRENT.json` replace. Failures go to `failed/` (with `error.txt`), `--no-verify` to
  `unverified/`; neither moves the pointer.
- Portable manifest (schema 2): relative paths, plus library/screenplay snapshots and per-scene evidence
  copied into the generation. `verify` follows the pointer and is read-only from the CLI. A new `sidecars`
  check verifies that disabled subtitles/poster are absent.
- `util.run`: child processes in their own process group/session, per-stage timeouts
  (`AETHER_TIMEOUT_SCALE`), `taskkill /T` / `killpg` on timeout or interrupt, output streamed to disk
  with a bounded in-memory tail.
- New `aether status <film folder>`.

## Local results (Windows 11)

| Command | Result |
|---|---|
| `pytest -q` | 142 passed, 3 skipped (opt-in E2E) |
| `tests/test_concurrency.py` | lock contention across processes with holder diagnostics; crash release (< 2 s, lock file not deleted); bounded wait; two spellings of one output folder → one lock; timeout kills child **and grandchild**; failed run keeps a 300-char tail while the full log stays on disk; failed cache publish (simulated ENOSPC) leaves no record; pointer semantics (failed/unverified/crashed candidates never replace the current generation); dangling pointer rejected; CLI exit codes |
| E2E `test_hello_cold_then_warm` + `test_selective_rebuild_corruption_recovery_and_force` | 2 passed (run of fefbd0b; in-process, unaffected by the CLI fix) |
| E2E `test_concurrency_kill_resume_failed_verification_portability` | **passed in 74 s** after the CLI fix |

The fault-matrix E2E, on the real toolchain with isolated roots:

1. Three concurrent CLI jobs (two on the same output, one on another, shared cache): all exit 0, exactly
   **one** render across all generations, two coherent generations in `one/` and one in `two/`, each
   pointer's SHA-256 equals its film, both verify, no `*.partial*` left.
2. Job killed mid-render (render copy present): no surviving process mentions the temp root; nothing
   published (no `CURRENT.json`); the candidate is kept in `.candidates/`. The rerun exits 0 with all
   speech cached, exactly one new render record, and verifies.
3. Verification forced to fail: state `failed`; `CURRENT.json` byte-identical to before; candidate in `failed/`.
4. Published generation copied to another root: verifies there (read-only); no temp-root paths in the manifest output block.
5. Subtitles and poster off: the new generation has neither file; the `sidecars` check passes.

Limits: locking guarantees cover local filesystems only. Disk-full is simulated at the cache-publish
boundary, not exercised host-wide. "No orphan processes" is checked by command-line match on the
isolated temp root. Multi-file atomicity is not claimed: the pointer replace is the commit point.

## CI on 88a4895 (run 46298543584), observed

| Job | Result |
|---|---|
| unit windows-2022 | 145 tests: 142 passed, 3 allowed skips (opt-in E2E) |
| unit ubuntu-24.04 | 145 tests: 138 passed, 7 allowed skips (3 opt-in E2E + 4 Windows-only shim) |
| e2e windows-2022 | **3/3 passed, 0 skipped** (cold/warm, selective rebuild + corruption + force, concurrency/kill/resume/failed-verify/portability/sidecars) |
| e2e ubuntu-24.04 | **3/3 passed, 0 skipped** (same; Linux kill path uses process groups + `pgrep`) |

G3: **PASS** on 88a4895.
