"""A7 / AC-14: the verifier's audio check reads the film in windows; memory does not grow with film duration.

Oracles: expected_track (the A4 full-array formulation, kept as the reference) for the windowed expected track; tracemalloc
(numpy reports its buffers to it) for memory. Needs FFmpeg (present in the CI unit job).
"""
import shutil
import tracemalloc
from fractions import Fraction

import numpy as np
import pytest
import soundfile as sf

from aethercartoon import avaudio
from aethercartoon.expect import Expected, ExpLine, ExpScene

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg required")
SR, FPS = avaudio.SR, 30


def _exp(tmp, scene_s: float, n_scenes: int, every: float, blend_frames: int = 0, clip_s: float = 1.3):
    rng = np.random.default_rng(1)
    clips = {}
    for j in range(6):
        t = np.arange(int(clip_s * SR * (0.8 + 0.1 * j))) / SR
        x = 0.25 * np.sin(np.pi * t / t[-1]) ** 2 * rng.standard_normal(t.size)
        sf.write(str(tmp / f"c{j}.wav"), x, SR, subtype="FLOAT")
        clips[f"c{j}.wav"] = sf.read(str(tmp / f"c{j}.wav"))[0]
    fr = int(round(scene_s * FPS))
    scenes = []
    for i in range(n_scenes):
        sc = ExpScene(id=f"s{i}", index=i, duration=Fraction(fr, FPS), frames=fr, offset_frames=i * (fr - blend_frames), fps=FPS,
                      evidence=tmp, cast={}, captions=False)
        k, start = 0, 0.0
        while start < scene_s:                                # lines may run past the scene end (cut there) and overlap
            j = (i * 7 + k) % 6
            sc.lines.append(ExpLine(index=k, scene=sc.id, who="mia", text=f"l{i}.{k}", voice="v", rel_start=start, rel_end=start + 1,
                                    start=sc.offset_frames / FPS + start, end=0, clip_src=f"c{j}.wav", clip_start=round(start, 3),
                                    wav=tmp / f"c{j}.wav"))
            k, start = k + 1, start + every
        scenes.append(sc)
    total = sum(s.frames for s in scenes) - blend_frames * (n_scenes - 1)
    exp = Expected(fps=FPS, width=640, height=360, canvas=(640, 360), blend=blend_frames / FPS, blend_frames=blend_frames, blend_exact=True,
                   frames=total, scenes=scenes, subtitles=False, poster=None, library={})
    return exp, clips


@pytest.mark.parametrize("blend", [0, 15])
def test_windowed_expected_track_is_bit_identical(tmp_path, blend):
    exp, clips = _exp(tmp_path, scene_s=2.4, n_scenes=4, every=0.7, blend_frames=blend)   # overlaps, fades, cut lines
    full = avaudio.expected_track(exp, clips)
    rng = np.random.default_rng(3)
    cuts = [(0, full.size), (0, 1), (full.size - 5, full.size + 100), (full.size, full.size + 10)]
    cuts += [tuple(sorted(rng.integers(0, full.size + 1, 2))) for _ in range(60)]
    for a, b in cuts:
        got = avaudio.expected_segment(exp, clips, int(a), int(b))
        assert np.array_equal(got, full[a:b]), (a, b)


def _film(tmp, exp, clips, minutes_tag: str, noise: float = 1e-4):
    path = tmp / f"film-{minutes_tag}.wav"
    with sf.SoundFile(str(path), "w", SR, 1, subtype="FLOAT") as out:
        step = avaudio.BLOCK
        total = int(round(exp.duration * SR))
        rng = np.random.default_rng(9)
        for a in range(0, total, step):
            x = avaudio.expected_segment(exp, clips, a, a + step)
            out.write(x + noise * rng.standard_normal(x.size))
    return path


def _measure(exp, film):
    tracemalloc.start()
    try:
        dlg, mix = avaudio.check_film_audio(exp, film)
        return tracemalloc.get_traced_memory()[1] / 2**20, dlg, mix
    finally:
        tracemalloc.stop()


def test_audio_check_memory_does_not_grow_with_duration(tmp_path):
    """AC-14 regression: 2 min vs 12 min of dense dialogue. The A6 formulation needed ~6 full-film float64 arrays plus
    full-film FFTs (measured: docs/campaign-a/evidence/A7-*); the windowed one a fixed working set."""
    peaks = {}
    for minutes in (2, 12):
        d = tmp_path / f"m{minutes}"
        d.mkdir()
        exp, clips = _exp(d, scene_s=30.0, n_scenes=minutes * 2, every=2.5)
        film = _film(d, exp, clips, str(minutes))
        peak, dlg, mix = _measure(exp, film)
        assert dlg["status"] == "PASS" and mix["status"] == "PASS", (minutes, dlg.get("lines", [])[:2], mix.get("problems"))
        peaks[minutes] = peak
    full_film_array_mb = 12 * 60 * SR * 8 / 2**20                      # one float64 copy of the 12-min film: 88 MB
    assert peaks[12] <= peaks[2] * 1.25 + 4, peaks
    assert peaks[12] < full_film_array_mb, peaks


def test_film_decode_failure_and_tail_after_end(tmp_path):
    exp, clips = _exp(tmp_path, scene_s=3.0, n_scenes=2, every=1.0)
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a film")
    with pytest.raises(ValueError, match="cannot decode"):
        avaudio.check_film_audio(exp, bad)
    full = avaudio.expected_track(exp, clips)
    tail = np.concatenate([full, 0.05 * np.ones(SR)])                 # one second of audio after the expected end
    sf.write(str(tmp_path / "tail.wav"), tail, SR, subtype="FLOAT")
    _, mix = avaudio.check_film_audio(exp, tmp_path / "tail.wav")
    assert mix["status"] == "FAIL" and any("after the expected end" in p for p in mix["problems"])


def test_unicode_paths(tmp_path):
    """A7 checklist: film, clips and evidence under a non-ASCII folder (Greek, accents, CJK, spaces) go through the
    FFmpeg/soundfile windowed path exactly like ASCII ones."""
    d = tmp_path / "ταινία ünï 映画"
    d.mkdir()
    exp, clips = _exp(d, scene_s=3.0, n_scenes=2, every=1.0)
    film = _film(d, exp, clips, "ü")
    dlg, mix = avaudio.check_film_audio(exp, film)
    assert dlg["status"] == "PASS" and mix["status"] == "PASS", (dlg.get("lines", [])[:1], mix.get("problems"))
