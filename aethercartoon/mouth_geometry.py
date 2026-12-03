"""Rectify decoded mouth pixels into the observed SVG mouth's local plane.

This corrects head rotation/scale/shear without changing a mouth shape or its
acceptance thresholds. Legacy rigs retain their calibrated face-width method.
"""
from __future__ import annotations

import math

import numpy as np


def local_roi(rows: list[dict]) -> tuple[float, float, float, float] | None:
    boxes = []
    padding = []
    for row in rows:
        box, matrix = row.get("mouth_local"), row.get("mouth_matrix")
        if not (isinstance(box, list) and len(box) == 4 and isinstance(matrix, list) and len(matrix) == 6):
            return None
        if any(type(n) not in (int, float) or not math.isfinite(n) for n in box + matrix):
            return None
        if box[2] <= 0 or box[3] < 0 or abs(matrix[0] * matrix[3] - matrix[1] * matrix[2]) < 1e-8:
            return None
        pad = row.get("mouth_padding")
        if type(pad) not in (int, float) or not math.isfinite(pad) or not 1 <= pad <= 20:
            return None
        boxes.append(box)
        padding.append(pad)
    if not boxes:
        return None
    # The affine transform removes the positional uncertainty that required the
    # legacy face crop's broad padding. Include every observed outline, its full
    # stroke, and one local unit for antialiasing; don't dilute it with the face.
    pad = max(padding)
    x0, y0 = min(b[0] for b in boxes)-pad, min(b[1] for b in boxes)-pad
    x1, y1 = max(b[0]+b[2] for b in boxes)+pad, max(b[1]+b[3] for b in boxes)+pad
    if max(b[3] for b in boxes) <= 0:
        return None
    return x0, y0, x1-x0, y1-y0


def output_bounds(roi, matrix, sx: float, sy: float, width: int, height: int):
    x, y, w, h = roi
    a, b, c, d, e, f = matrix
    points = [((a*u + c*v + e)*sx, (b*u + d*v + f)*sy) for u, v in
              ((x, y), (x+w, y), (x, y+h), (x+w, y+h))]
    x0, y0 = math.floor(min(p[0] for p in points))-1, math.floor(min(p[1] for p in points))-1
    x1, y1 = math.ceil(max(p[0] for p in points))+1, math.ceil(max(p[1] for p in points))+1
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        return None
    return x0, y0, x1-x0, y1-y0


def minimum_size(roi, rows, sx: float, sy: float) -> tuple[float, float]:
    w = min(math.hypot(r["mouth_matrix"][0]*sx, r["mouth_matrix"][1]*sy)*roi[2] for r in rows)
    h = min(math.hypot(r["mouth_matrix"][2]*sx, r["mouth_matrix"][3]*sy)*roi[3] for r in rows)
    return w, h


def rectify(image: np.ndarray, bounds, matrix, roi, shape, sx: float, sy: float) -> np.ndarray:
    """Bilinear samples at output pixel centres, without adding/changing pixels."""
    out_h, out_w = shape
    x, y, w, h = roi
    u, v = np.meshgrid(x + (np.arange(out_w)+.5)*w/out_w, y + (np.arange(out_h)+.5)*h/out_h)
    a, b, c, d, e, f = matrix
    px, py = (a*u + c*v + e)*sx - bounds[0] - .5, (b*u + d*v + f)*sy - bounds[1] - .5
    if np.min(px) < 0 or np.min(py) < 0 or np.max(px) > image.shape[1]-1 or np.max(py) > image.shape[0]-1:
        raise ValueError("mouth transform samples outside its decoded crop")
    ix, iy = np.floor(px).astype(int), np.floor(py).astype(int)
    jx, jy = np.minimum(ix+1, image.shape[1]-1), np.minimum(iy+1, image.shape[0]-1)
    fx, fy = px-ix, py-iy
    return ((1-fx)*(1-fy)*image[iy,ix] + fx*(1-fy)*image[iy,jx]
            + (1-fx)*fy*image[jy,ix] + fx*fy*image[jy,jx])
