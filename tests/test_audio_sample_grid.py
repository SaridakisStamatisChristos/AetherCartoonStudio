"""Independent native-clock fixture: downsample-before-placement loses phase."""
from fractions import Fraction
import shutil

import numpy as np
import pytest
import soundfile as sf

from aethercartoon import avaudio
from aethercartoon.expect import Expected, ExpLine, ExpScene

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg required")
NATIVE = 48000


@pytest.fixture
def native_case(tmp_path):
    # Construct the film independently at 48 kHz, without expected_track or
    # expected_segment. A 49-frame scene at 24 fps is 98,000 native samples but
    # 32,666 2/3 samples after downsampling to the former verifier rate.
    t = np.arange(38400) / NATIVE
    clip = .12 * np.sin(np.pi * t / .8) ** 2 * (np.sin(2*np.pi*1700*t) + .6*np.sin(2*np.pi*3300*t))
    source = tmp_path / "source.wav"
    sf.write(source, clip, NATIVE, subtype="FLOAT")
    pcm = np.zeros(3 * 98000)
    scenes = []
    for i in range(3):
        at = i * 98000 + 12000
        pcm[at:at+len(clip)] = clip
        scene = ExpScene(f"s{i}", i, Fraction(49, 24), 49, i*49, 24, tmp_path, {}, False)
        scene.lines.append(ExpLine(i, scene.id, "hero", "fixture", "voice", .25, 1.05,
                                   i*49/24+.25, i*49/24+1.05, clip_src="source.wav", clip_start=.25, wav=source))
        scenes.append(scene)
    exp = Expected(fps=24, width=640, height=360, canvas=(640,360), blend=0, blend_frames=0,
                   blend_exact=True, frames=147, scenes=scenes, subtitles=False, poster=None, library={})
    film = tmp_path / "film.wav"
    sf.write(film, pcm, NATIVE, subtype="FLOAT")
    return exp, film, pcm


def test_native_clock_preserves_fractional_scene_boundary_phase(native_case):
    exp, film, _ = native_case
    _, legacy_mix = avaudio.check_film_audio(exp, film, sr=16000)
    assert legacy_mix["status"] == "FAIL"  # original false rejection, deliberately retained
    dialogue, mix = avaudio.check_film_audio(exp, film)
    assert dialogue["status"] == mix["status"] == "PASS", (dialogue, mix)


@pytest.mark.parametrize("corruption", ["added_audio", "delayed_audio"])
def test_native_clock_still_rejects_audio_counterexamples(native_case, tmp_path, corruption):
    exp, _, pcm = native_case
    damaged = pcm.copy()
    if corruption == "added_audio":
        t = np.arange(6000) / NATIVE
        damaged[:len(t)] += .05 * np.sin(2*np.pi*2100*t)
    else:
        shift = 1920  # 40 ms exceeds the documented 20 ms dialogue bound
        damaged = np.r_[np.zeros(shift), damaged[:-shift]]
    path = tmp_path / "damaged.wav"
    sf.write(path, damaged, NATIVE, subtype="FLOAT")
    dialogue, mix = avaudio.check_film_audio(exp, path)
    assert mix["status"] == "FAIL"
    if corruption == "delayed_audio":
        assert dialogue["status"] == "FAIL"
