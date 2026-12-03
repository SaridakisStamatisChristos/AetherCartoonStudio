"""Pixel-centre and painted-bound expectations independent of the SVG compiler."""
import copy

import numpy as np
import pytest

from aethercartoon import mouth_geometry as M


def row():
    return {"mouth_local": [-2, -1, 4, 2], "mouth_matrix": [2, 0, 0, 3, 50, 40], "mouth_padding": 1.5}


def test_painted_union_contains_all_strokes():
    a, b = row(), row()
    b.update(mouth_local=[-1, -3, 2, 6], mouth_padding=2)
    assert M.local_roi([a, b]) == (-4, -5, 8, 10)


@pytest.mark.parametrize("matrix,bounds,first,dx,dy", [
    ([2, 0, 0, 3, 50, 40], (45, 36, 10, 8), 121.5, 1, 2),
    ([0, 2, -3, 0, 50, 40], (46, 35, 8, 10), 125.5, 2, -1),
])
def test_rectification_preserves_an_analytic_pixel_plane(matrix, bounds, first, dx, dy):
    # Pixel intensity I(x,y)=x+2y at source pixel centres. The independently
    # calculated rotated/scaled plane must survive bilinear rectification.
    yy, xx = np.mgrid[:100, :100]
    full = (xx+.5) + 2*(yy+.5)
    roi = (-2, -1, 4, 2)
    assert M.output_bounds(roi, matrix, 1, 1, 100, 100) == bounds
    x, y, w, h = bounds
    result = M.rectify(full[y:y+h, x:x+w], bounds, matrix, roi, (6, 8), 1, 1)
    expected = first + dx*np.arange(8) + dy*np.arange(6)[:,None]
    np.testing.assert_allclose(result, expected, atol=1e-10)


@pytest.mark.parametrize("patch", [
    {"mouth_matrix": [0, 0, 0, 0, 0, 0]}, {"mouth_matrix": [1, 0, 0, float("nan"), 0, 0]},
    {"mouth_local": [-2, -1, 0, 2]}, {"mouth_padding": True}, {"mouth_padding": -1},
])
def test_invalid_geometry_is_not_measurable(patch):
    value = row()
    value.update(patch)
    assert M.local_roi([value]) is None


def test_missing_transform_and_out_of_frame_geometry_are_not_fallbacks():
    value = row()
    del value["mouth_matrix"]
    assert M.local_roi([value]) is None
    assert M.output_bounds((-2,-1,4,2), [2,0,0,3,0,0], 1,1,100,100) is None


def test_corrupt_crop_transform_cannot_sample_unrelated_pixels():
    with pytest.raises(ValueError, match="outside"):
        M.rectify(np.ones((8,10)), (45,36,10,8), [2,0,0,3,500,40], (-2,-1,4,2), (6,8), 1,1)
