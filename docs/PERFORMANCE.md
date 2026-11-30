# Performance and resources (A7)

What a production costs in time, memory and disk, what limits it, and the settings that change it. Figures are from one
Windows laptop (AMD Ryzen 9 7845HX, 12 cores / 24 threads, 15.2 GB RAM of which typically 3-6 GB free), one run per
measurement (A7 evidence: `docs/campaign-a/evidence/A7-cpu-performance-20261130.md`). Do not read them as guarantees
for other machines; measure there with `scripts/bench/bench.py`.

## Where the time goes

Rendering (HyperFrames: one headless Chrome per capture worker, screenshot capture, x264 encode) is 70-80 % of a cold
production. Speech (Kokoro) and lip-sync/compile (Rhubarb + character compiler) for scene *n+1* run while scene *n*
renders (`AETHER_PREPARE_AHEAD=0` makes production strictly serial). Verification runs its full-film decode, DOM probes
and contact sheet concurrently with the audio checks.

| film (1080p30, quality `looks`) | cold | warm (all cached) |
|---|---|---|
| a-day-out, 70 s, 2 scenes | ~250 s | ~35 s |
| longform-2min, 123 s, 5 scenes | 340-560 s (3 vs 1-2 workers) | ~40 s |
| longform-5min, 327 s, 12 scenes | ~1020 s (2 workers) | ~145 s |

## What limits speed: memory, then cores

Software capture costs ~0.38 CPU-seconds per frame. On this laptop the CPU is mostly idle during rendering; the number
of capture workers is limited by **free RAM**. The engine passes `--workers N` to HyperFrames (which also skips its
~10 s per-scene capture calibration):

```
N = min(HyperFrames rule, memory cap)
HyperFrames rule: 1 below 60 frames; else max(2 if frames >= 120 else 1, min(cores - 2, frames // 30, 6))
memory cap:       max(1, (available_MB - 1024 - 1200 * a) // (800 * a))     a = canvas area / 1920x1080
```

`cores` is the logical CPU count. The memory model is measured, software capture, 1080p: a render costs a fixed ~1.2 GB
(Node + HyperFrames' x264 encoder, which runs one thread per logical CPU: ~0.85 GB alone) plus ~0.5-0.8 GB per capture
browser; 1 GB of RAM is always left free. At 1080p: 1 worker below 3.8 GB free, 2 workers at 3.8-4.6 GB, 3 at 4.6-5.4
GB, up to HyperFrames' maximum of 6. Closing other applications before a production therefore speeds it up directly.

On a machine with few cores the CPU becomes the limit instead (more workers than cores only contend). Expect roughly
proportional slow-down with fewer or slower cores; verify with the benchmark.

## Memory bounds

- Verification reads the film's audio in windows (~40-45 MB for any film length; the A6 formulation held the whole film
  in RAM: 515 MB at 10 minutes) and decodes mouth/motion crops scene by scene (resident peak ~200 MB, was 2.9 GB).
- Subprocess output is streamed to log files with a bounded tail in memory.
- The production's Python process stays at ~0.5 GB (peak ~0.85 GB when the speech model loads) and does not grow with
  the number of scenes.

## Disk

| per minute of film | |
|---|---|
| cache (speech, renders, parts, films; reused) | ~30 MB |
| build (compiled compositions) | ~4 MB |
| each kept generation (film, sidecars, logs) | ~12 MB |
| transient during a render (largest scene) | ~0.6 GB |

A 30-minute film needs roughly 1.4 GB of cache/build/output plus ~1 GB of free space for the renderer's temporary
files. Old generations and caches can be deleted; nothing re-downloads.

## Settings

| variable | default | effect |
|---|---|---|
| `AETHER_RENDER_WORKERS` | rule above | `N` forces N capture workers (max 16); `auto` lets HyperFrames size the pool and calibrate |
| `PRODUCER_BROWSER_GPU_MODE` | `software` | `hardware` / `auto` capture with the GPU: less CPU, **not reproducible** (two renders of the same composition differed in ~20 % of frames). Part of the render cache key |
| `HF_STATIC_DEDUP` | `false` | HyperFrames' held-frame reuse; costs ~6-13 s of start-up per scene and saved ~2 s on character scenes. Frames are identical either way |
| `AETHER_PREPARE_AHEAD` | on | `0`: no overlap of speech/compile with rendering |
| `AETHER_PERF` | unset | file to append stage timings to (JSON lines), for any command |

Every production also writes `logs/perf.json` (wall, CPU, memory per stage, renderer phases, workers, GPU mode).

## Reproducibility

With software capture, re-producing the same screenplay on the same machine gives a byte-identical film (any worker
count). Across machines the film bytes can differ because HyperFrames' x264 encoder thread count follows the CPU count;
the verifier's oracles judge content, not bytes.
