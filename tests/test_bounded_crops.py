"""A7 / AC-14: streamed crops give exactly the single-pass crops while keeping only one scene span resident."""
import shutil
import subprocess

import numpy as np
import pytest

from aethercartoon import avvisual

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg required")
W, H = 320, 180


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    p = tmp_path_factory.mktemp("crops") / "f.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={W}x{H}:rate=24", "-frames:v", "120",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p)], check=True)
    return p


def _requests():
    # three 'scenes' (0-49, 40-89 overlapping like a fade, 95-119), mouth + motion boxes, several boxes per frame
    req, index = {}, {}
    for scene, frames in (("a", range(2, 50, 3)), ("b", range(40, 90, 4)), ("c", range(95, 120, 5))):
        for f in frames:
            for kind, box in (("mouth", (10 + f % 7, 20, 40, 30)), ("motion", (100, 30 + f % 5, 120, 90))):
                req.setdefault(f, []).append(box)
                index[(kind, scene, f, f)] = len(req[f]) - 1
    return req, index


def test_streamed_crops_equal_single_pass_in_any_access_order(film):
    req, index = _requests()
    ref = avvisual.grab_crops(film, req, W, H)
    sc = avvisual.StreamedCrops(film, req, index, W, H)
    try:
        frames = sorted(req)
        for order in (frames, frames, list(reversed(frames))):          # mouth pass, motion pass, worst case
            for f in order:
                got = sc[f]
                assert len(got) == len(ref[f]) and all(g.dtype == np.float64 and np.array_equal(g, r) for g, r in zip(got, ref[f])), f
        assert sc.restarts >= 1 and 41 in sc and 1 not in sc and len(sc) == len(req)
        full = sum(c.nbytes for v in ref.values() for c in v) / 8                 # all crops as uint8
        assert sc.peak_bytes < 0.7 * full                                     # one scene span resident, not the film
    finally:
        sc.close()


def test_short_film_raises_like_single_pass(film):
    req = {5: [(0, 0, 16, 16)], 500: [(0, 0, 16, 16)]}
    index = {("mouth", "a", 0, 5): 0, ("mouth", "a", 0, 500): 0}
    with pytest.raises(ValueError, match="fewer frames"):
        avvisual.grab_crops(film, req, W, H)
    sc = avvisual.StreamedCrops(film, req, index, W, H)
    with pytest.raises(ValueError, match="fewer frames"):
        sc[5]
    sc.close()


def test_unicode_path_gives_the_same_crops(film, tmp_path):
    """A7 checklist: a non-ASCII film path (Greek, accents, CJK, spaces) streams the same crops."""
    d = tmp_path / "ταινία ünï 映画"
    d.mkdir()
    uni = d / "φιλμ é.mp4"
    shutil.copyfile(film, uni)
    req, index = _requests()
    ref = avvisual.grab_crops(film, req, W, H)
    sc = avvisual.StreamedCrops(uni, req, index, W, H)
    try:
        assert all(np.array_equal(a, b) for f in sorted(req) for a, b in zip(sc[f], ref[f]))
    finally:
        sc.close()
