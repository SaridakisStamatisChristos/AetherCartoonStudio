"""A7 / AC-14 reproducer: does the verifier's audio check need memory proportional to film duration?

    python docs/campaign-a/evidence/A7-repro-ac14.py [--minutes 1 5 10 30] [--work DIR]

1. Build (this process): for each duration, a synthetic film audio track (WAV, 48 kHz mono) of 30-s scenes with a
   1.0-1.6 s noise-burst 'line' every 2.5 s (8 distinct source clips, 24 kHz like Kokoro), and the Expected schedule.
2. Measure (a FRESH process per duration): the exact audio path of verify_film -- decode the source clips, decode the
   film, run the dialogue + audio_mix checks -- under tracemalloc (numpy reports its buffers to it), plus the OS peak
   RSS of the measuring process before/after. Prints one JSON row per duration.

Oracle: memory of the audio check must not grow with duration beyond the per-line/window working set. AC-14 is
reproduced if the traced peak grows roughly linearly with duration. The check's verdict (PASS) is printed too, so a
bounded-memory implementation can be compared on the same inputs.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

SCENE_S, EVERY_S, FPS, CLIP_SR, FILM_SR = 30, 2.5, 30, 24000, 48000


def _clip(seed: int):
    import numpy as np

    rng = np.random.default_rng(seed)
    secs = 1.0 + 0.6 * rng.random()
    t = np.arange(int(secs * CLIP_SR)) / CLIP_SR
    env = np.sin(np.pi * t / secs) ** 2 * (0.6 + 0.4 * np.sin(2 * np.pi * 4.3 * t) ** 2)
    return (0.25 * env * rng.standard_normal(t.size)).astype("float64")


def schedule(minutes: float, work: Path):
    """The Expected object (schema as built by expect.build) for a film of `minutes`."""
    from fractions import Fraction

    from aethercartoon.expect import Expected, ExpLine, ExpScene

    scenes, n_sc = [], int(round(minutes * 60 / SCENE_S))
    fr = SCENE_S * FPS
    for i in range(n_sc):
        sc = ExpScene(id=f"s{i}", index=i, duration=Fraction(SCENE_S), frames=fr, offset_frames=i * fr, fps=FPS, evidence=work,
                      cast={}, captions=False)
        k = 0
        while (k + 1) * EVERY_S < SCENE_S - 1:
            j = (i * 13 + k) % 8
            start = 0.5 + k * EVERY_S
            sc.lines.append(ExpLine(index=len(sc.lines), scene=sc.id, who="mia", text=f"line {i}.{k}", voice="af_heart", rel_start=start,
                                    rel_end=start + 1.0, start=i * SCENE_S + start, end=i * SCENE_S + start + 1.0, clip_src=f"c{j}.wav",
                                    clip_start=start, wav=work / f"c{j}.wav"))
            k += 1
        scenes.append(sc)
    return Expected(fps=FPS, width=1920, height=1080, canvas=(1920, 1080), blend=0.0, blend_frames=0, blend_exact=True,
                    frames=n_sc * fr, scenes=scenes, subtitles=False, poster=None, library={})


def build(minutes: float, work: Path) -> Path:
    import numpy as np
    import soundfile as sf

    work.mkdir(parents=True, exist_ok=True)
    for j in range(8):
        if not (work / f"c{j}.wav").is_file():
            sf.write(str(work / f"c{j}.wav"), _clip(j), CLIP_SR, subtype="PCM_16")
    film = work / f"film-{minutes:g}min.wav"
    if film.is_file():
        return film
    exp = schedule(minutes, work)
    clips = {f"c{j}.wav": sf.read(str(work / f"c{j}.wav"))[0] for j in range(8)}
    with sf.SoundFile(str(film), "w", FILM_SR, 1, subtype="FLOAT") as out:      # written per scene: setup stays small
        for sc in exp.scenes:
            track = np.zeros(SCENE_S * CLIP_SR)
            for ln in sc.lines:
                x = clips[ln.clip_src]
                a = int(round(ln.clip_start * CLIP_SR))
                track[a:a + x.size] += x
            out.write(np.interp(np.arange(SCENE_S * FILM_SR) / FILM_SR, np.arange(track.size) / CLIP_SR, track))
    return film


def measure(minutes: float, work: Path) -> dict:
    import tracemalloc

    from aethercartoon import avaudio
    from aethercartoon.perf import _mem

    exp = schedule(minutes, work)
    film = work / f"film-{minutes:g}min.wav"
    rss0, peak0 = _mem()
    tracemalloc.start()
    t = time.perf_counter()
    if hasattr(avaudio, "check_film_audio"):                       # the bounded implementation (A7)
        impl = "check_film_audio"
        dlg, mix = avaudio.check_film_audio(exp, film)
    else:                                                          # the code path of verify_film at the A6 baseline
        impl = "decode+check_dialogue"
        clips = {}
        for ln in exp.lines:
            if ln.wav is not None and ln.clip_src not in clips:
                clips[ln.clip_src] = avaudio.decode(ln.wav)
        dlg, mix = avaudio.check_dialogue(exp, avaudio.decode(film), clips)
    wall = time.perf_counter() - t
    _, traced_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss1, peak1 = _mem()
    return {"minutes": minutes, "impl": impl, "lines": len(exp.lines), "traced_peak_mb": round(traced_peak / 2**20, 1),
            "rss_before_mb": round(rss0, 1), "process_peak_rss_mb": round(peak1, 1), "wall_s": round(wall, 2),
            "dialogue": dlg["status"], "audio_mix": mix["status"], "worst_margin_db": mix.get("worst_margin_db"),
            "gain_db": dlg.get("film_dialogue_gain_db")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, nargs="+", default=[1, 5, 10, 30])
    ap.add_argument("--work", type=Path, default=ROOT / "reports" / "a7" / "ac14")
    ap.add_argument("--measure", type=float, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.measure is not None:
        print(json.dumps(measure(a.measure, a.work)))
        return
    for m in a.minutes:
        build(m, a.work)
    for m in a.minutes:
        out = subprocess.run([sys.executable, __file__, "--work", str(a.work), "--measure", str(m)], capture_output=True, text=True)
        print(out.stdout.strip() or f'{{"minutes": {m}, "error": {json.dumps(out.stderr.strip()[-600:])}}}', flush=True)


if __name__ == "__main__":
    main()
