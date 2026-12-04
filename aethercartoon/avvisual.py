"""Rendered-frame checks against the DOM probe (A4 / AC-07, INV-06, INV-07).

The probe (probe.py) says where each rig's face/mouth/body is and what its mouth-open channel (`mieng`) and pose
channels are at frame times. These checks compare that intent with the PIXELS of the rendered film:

  mouth      per spoken line of a visible rig: crop a fixed-size mouth ROI anchored on the rig's mouth-group origin
             (A8; the face box before; mouth-shape changes cannot move the crop), measure v(t) = mean |ROI(t) - its
             nearest closed reference| (closed: lowest-opening frames near the line's minimum, A8), and require it to
             follow mieng(t): Pearson r >= MOUTH_R_MIN and open-minus-closed contrast >= MOUTH_CONTRAST_MIN grey levels.
             Also: the rig's mieng must actually move during the line (DOM follows the cues), and the line's
             speakCues step must use this line's own cue file. Off-screen/hidden speakers and narrators: N/A.
             ROI smaller than MIN_ROI_PX in the output: UNVERIFIED (too small to measure), never PASS.
  motion     per visible rig and scene: over the sample pairs where the DOM pose changes by >= POSE_EPS, the rendered
             body crops (blurred, aligned by best translation within +-ALIGN_PX at analysis scale, so a camera pan over
             a frozen frame is compensated) must change by >= MOTION_PEAK_MIN grey levels at least once and by
             >= MOTION_MEAN_MIN on average (or follow the pose change: rank correlation >= MOTION_RHO_MIN, A5).
             A9 / NEW-A8-05: when one limb's own pose channels change by >= POSE_EPS, the same change is also measured
             on that limb's probed box (body crop's downscale, body's sub-pixel camera shift) and the pair counts the
             larger value, so a thin arm swing of a small character is not diluted over the whole body. A scene whose
             rigs do not move in the DOM is an intentionally static shot: N/A, not FAIL.
  continuity DOM rig identity per cast member and scene (host element id -> registered rig), and one runtime bundle
             digest across scenes; voices are bound in expect.py.
  captions   burned-in captions: at each line's midpoint the DOM caption is visible and its words belong to a line
             spoken then. Pixel legibility is NOT measured (reported as a limitation).

Thresholds are calibrated on labeled fixtures (docs/campaign-a/evidence/A4-*.md); they are not perceptual
guarantees. Frames inside transition blends are never sampled.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path

import numpy as np

from .config import AetherError
from . import mouth_geometry

MOUTH_R_MIN = 0.8
MOUTH_CONTRAST_MIN = 5.0
MOUTH_MIENG_SPREAD = 0.15
MIN_ROI_PX = 10
MOUTH_ALIGN_PX = 2
MOUTH_SCALE_TOL = 0.10     # A5 / NEW-A5-03: a closed-mouth reference must be within 10 % of the frame's face width
MIN_MOUTH_SAMPLES = 8
MAX_MOUTH_SAMPLES = 36
MOTION_STEP_S = 0.5
MOTION_PEAK_MIN = 2.1       # A4: 2.4. A5 (NEW-A5-02, labelled 26 positive / 52 negative rigs): positives >= 2.27, negatives <= 1.92
MOTION_MEAN_MIN = 1.9       # positives >= 2.35 in A4; A5: long talking scenes go down to 1.23 (many small-gesture pairs)
MOTION_RHO_MIN = 0.7        # A5: ...so "mean >= 1.9 OR rank correlation of rendered with pose change >= 0.7" (positives that
MOTION_RHO_PAIRS = 8        #     need it: 0.815-0.904); rho counts only with >= 8 sampled pairs
POSE_EPS = 10.0       # summed |change| of the rig pose channels between two samples (idle drift: 3-8)
MECHANICAL_POSE_EPS = .01  # planar rig coordinates / expression fractions, above the 5-decimal probe precision
IGNORE_CHANNELS = {"mieng"}      # the mouth is checked by 'mouth'; motion is about the body
# A9 / NEW-A8-05: pose channels each limb group of the person rig moves (probe.js LIMBS: armX = batX group, which holds
# the forearm and hand; legX = chanX group, which holds the shin and foot). When a sample pair's change in one limb's
# channels is >= POSE_EPS, the rendered change is also measured on that limb's own box (union of both frames) and the
# pair counts the larger of body and limb change. On the whole-body box a thin arm swing of a small character was
# diluted below the thresholds (false FAIL on a correctly animated film). MOTION_REGION = "body": A4-A8 behaviour.
LIMB_CHANNELS = {"armL": ("batL", "cangL", "vungL"), "armR": ("batR", "cangR", "vungR"),
                 "petTail": ("duoi", "duoiCong"),  # native visible tail; same A9 body-scale camera compensation
                 "legL": ("duiL", "ongL", "nhacL"), "legR": ("duiR", "ongR", "nhacR"),
                 "mechanicalArm": ("mechanical.arm.joint.x", "mechanical.arm.joint.y", "mechanical.arm.end.x", "mechanical.arm.end.y"),
                 "mechanicalFace": ("mechanical.level", "mechanical.blink", "mechanical.turn"),
                 "mechanicalEyes": ("mechanical.level", "mechanical.blink", "mechanical.turn"),
                 "mechanicalSmile": ("mechanical.level", "mechanical.turn"),
                 "mechanicalCheek": ("mechanical.level", "mechanical.turn"),
                 "mechanicalAntenna": ("mechanical.level",), "mechanicalWheels": ("mechanical.wheel",),
                 "mechanicalLegL": ("mechanical.legs.0.joint.x", "mechanical.legs.0.joint.y", "mechanical.legs.0.end.x", "mechanical.legs.0.end.y"),
                 "mechanicalLegR": ("mechanical.legs.1.joint.x", "mechanical.legs.1.joint.y", "mechanical.legs.1.end.x", "mechanical.legs.1.end.y")}
MOTION_REGION = "limb"
ALIGN_PX = 6
ANALYSIS_H = 96
OPEN_SHAPES = set("BCDEFGH")


# --------------------------------------------------------------------------------------------- frames
def grab_crops(film: Path, requests: dict[int, list[tuple[int, int, int, int]]], width: int, height: int) -> dict[int, list[np.ndarray]]:
    """Decode only the requested frame indices (one FFmpeg pass, streamed) and return grey crops (x, y, w, h)."""
    """Frame-exact: the film is decoded once in presentation order and streamed; only requested frames are kept
    (no seeking, no select-expression limits). Memory holds only the crops."""
    if not requests:
        return {}
    last = max(requests)
    out: dict[int, list[np.ndarray]] = {}
    size = width * height
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(film), "-map", "0:v:0", "-vf", "format=gray", "-fps_mode", "passthrough",
                             "-frames:v", str(last + 1), "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for n in range(last + 1):
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            if n in requests:
                img = np.frombuffer(buf, dtype=np.uint8).reshape(height, width)
                out[n] = [img[y:y + h, x:x + w].astype(np.float64) for x, y, w, h in requests[n]]
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
    if len(out) != len(requests):
        raise ValueError(f"the film has fewer frames than expected: got {len(out)} of {len(requests)} requested (last {last})")
    return out


class StreamedCrops(Mapping):
    """crops[frame] -> the requested grey crops of that film frame (float64), decoded on demand (A7 / AC-14).

    Same values as grab_crops (stored as the decoded uint8, converted on access). Frames are decoded forward in one
    FFmpeg stream; on a miss the span [first, last] of the requests of the scene containing that frame is loaded and
    everything outside it is dropped, so memory is bounded by the largest scene's crops instead of the film's. Going
    back (the motion pass after the mouth pass) restarts the stream. A short film raises ValueError like grab_crops."""

    def __init__(self, film: Path, requests: dict[int, list], index: dict, width: int, height: int):
        self.film, self.req, self.w, self.h = film, requests, width, height
        spans: dict[str, list[int]] = {}
        for (_, scene, _, frame) in index:
            spans.setdefault(scene, []).append(frame)
        self.spans = sorted((min(v), max(v)) for v in spans.values())
        self.resident: dict[int, list[np.ndarray]] = {}
        self.proc, self.pos, self.decoded_frames, self.restarts, self.peak_bytes = None, 0, 0, 0, 0

    def __iter__(self):
        return iter(self.req)

    def __len__(self) -> int:
        return len(self.req)

    def __contains__(self, f) -> bool:
        return f in self.req

    def __getitem__(self, f: int) -> list[np.ndarray]:
        if f not in self.req:
            raise KeyError(f)
        if f not in self.resident:
            self._load(f)
        return [c.astype(np.float64) for c in self.resident[f]]

    def _start(self) -> None:
        self.close()
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(self.film), "-map", "0:v:0", "-vf", "format=gray", "-fps_mode", "passthrough",
                                      "-frames:v", str(max(self.req) + 1), "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.pos = 0

    def _load(self, f: int) -> None:
        lo, hi = next(((a, b) for a, b in self.spans if a <= f <= b), (f, f))
        self.resident = {k: v for k, v in self.resident.items() if lo <= k <= hi}
        if self.proc is None or self.pos > lo and any(k not in self.resident for k in self.req if lo <= k < self.pos):
            if self.proc is not None:
                self.restarts += 1
            self.resident = {}
            self._start()
        size = self.w * self.h
        while self.pos <= hi:
            buf = self.proc.stdout.read(size)
            if len(buf) < size:
                self.close()
                raise ValueError(f"the film has fewer frames than expected: got {self.pos} decoded, frame {f} requested (last {max(self.req)})")
            n, self.pos = self.pos, self.pos + 1
            self.decoded_frames += 1
            if lo <= n and n in self.req:
                img = np.frombuffer(buf, dtype=np.uint8).reshape(self.h, self.w)
                self.resident[n] = [img[y:y + h, x:x + w].copy() for x, y, w, h in self.req[n]]
        self.peak_bytes = max(self.peak_bytes, sum(c.nbytes for v in self.resident.values() for c in v))

    def close(self) -> None:
        if self.proc is not None:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait()
            self.proc = None


def _resize(img: np.ndarray, h: int, w: int) -> np.ndarray:
    ys = (np.arange(h) * img.shape[0] / h).astype(int)
    xs = (np.arange(w) * img.shape[1] / w).astype(int)
    return img[np.ix_(ys, xs)]


def _area(img: np.ndarray, target_h: int) -> np.ndarray:
    f = max(1, img.shape[0] // target_h)
    h, w = img.shape[0] // f * f, img.shape[1] // f * f
    return img[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)) if f > 1 else img


def _blur(img: np.ndarray) -> np.ndarray:
    """3x3 box blur: suppresses sub-pixel resampling differences (camera pans/zooms) before comparing poses."""
    p = np.pad(img, 1, mode="edge")
    return sum(p[dy:dy + img.shape[0], dx:dx + img.shape[1]] for dy in range(3) for dx in range(3)) / 9.0


def aligned_mad(a: np.ndarray, b: np.ndarray, radius: int = ALIGN_PX) -> float:
    """Min over integer shifts |dx|,|dy| <= radius of the mean absolute difference on the overlap."""
    return aligned_mad_at(a, b, radius)[0]


def aligned_mad_at(a: np.ndarray, b: np.ndarray, radius: int = ALIGN_PX, centre: tuple[int, int] = (0, 0)) -> tuple[float, tuple[int, int]]:
    """(min mean absolute difference, its shift (dy, dx)) over integer shifts within +-radius of ``centre``."""
    best, at = math.inf, centre
    h, w = a.shape
    for dy in range(centre[0] - radius, centre[0] + radius + 1):
        for dx in range(centre[1] - radius, centre[1] + radius + 1):
            ya, yb = max(0, dy), max(0, -dy)
            xa, xb = max(0, dx), max(0, -dx)
            hh, ww = h - abs(dy), w - abs(dx)
            if hh < h // 2 or ww < w // 2:
                continue
            d = float(np.mean(np.abs(a[ya:ya + hh, xa:xa + ww] - b[yb:yb + hh, xb:xb + ww])))
            if d < best:
                best, at = d, (dy, dx)
    return best, at


def _pearson(x: list[float], y: list[float]) -> float:
    xa, ya = np.asarray(x, float), np.asarray(y, float)
    if xa.size < 3 or xa.std() < 1e-9 or ya.std() < 1e-9:
        return 0.0
    return float(np.corrcoef(xa, ya)[0, 1])


def read_cues(path: Path) -> dict | None:
    try:
        m = re.search(r"\]\s*=\s*(\{.*\})\s*;?\s*$", path.read_text(encoding="utf-8"), re.S)      # window.VOICE_CUES["k"] = {...};
        return json.loads(m.group(1)) if m else None
    except (OSError, ValueError):
        return None


# --------------------------------------------------------------------------------------------- plan
class ScenePlan:
    """Frame times to probe for one scene, and the crops each check needs."""

    def __init__(self, exp, sc):
        self.exp, self.sc = exp, sc
        fps, n = exp.fps, sc.frames
        lo = exp.blend_frames if sc.index > 0 else 0
        hi = n - (exp.blend_frames if sc.index < len(exp.scenes) - 1 else 0)
        self.ok_frame = lambda k: lo <= k < hi
        self.mouth: dict[int, list[int]] = {}
        for ln in sc.lines:
            if ln.narrator:
                continue
            a, b = math.ceil(ln.rel_start * fps), math.floor(ln.rel_end * fps)
            ks = [k for k in range(a, b + 1) if self.ok_frame(k)]
            if len(ks) > MAX_MOUTH_SAMPLES:
                ks = [ks[round(i * (len(ks) - 1) / (MAX_MOUTH_SAMPLES - 1))] for i in range(MAX_MOUTH_SAMPLES)]
            self.mouth[ln.index] = ks
        self.motion = [k for k in (round((MOTION_STEP_S / 2 + i * MOTION_STEP_S) * fps) for i in range(int(float(sc.duration) / MOTION_STEP_S)))
                       if self.ok_frame(k)]
        for actor in getattr(sc, "mechanical", []):
            for step in actor["steps"]:
                for fraction in (0, .25, .5, .75, 1):
                    k = round((sc.world_offset + step["start"] + fraction * step["duration"]) * fps)
                    self.motion.extend(j for j in (k - 1, k, k + 1) if self.ok_frame(j))
        if getattr(sc, "mechanical", []):
            self.motion = sorted(set(self.motion))
        self.caption = {ln.index: round((ln.rel_start + ln.rel_end) / 2 * fps) for ln in sc.lines if sc.captions and ln.rel_end - ln.rel_start >= 0.4}
        self.caption = {i: k for i, k in self.caption.items() if self.ok_frame(k)}
        frames = set(self.motion) | set(self.caption.values())
        for ks in self.mouth.values():
            frames |= set(ks)
        self.frames = sorted(frames)

    def times(self) -> list[float]:
        return [k / self.exp.fps for k in self.frames]


def _sample_map(probe: dict, plan: ScenePlan) -> dict[int, dict]:
    return {k: s for k, s in zip(plan.frames, probe["samples"])}


def _char(sample: dict, host: str) -> dict | None:
    return next((c for c in sample["chars"] if c.get("host") == host), None)


def _out_box(box, sx: float, sy: float, W: int, H: int):
    x, y, w, h = box
    X, Y, Wd, Ht = int(round(x * sx)), int(round(y * sy)), int(round(w * sx)), int(round(h * sy))
    if X < 0 or Y < 0 or X + Wd > W or Y + Ht > H or Wd <= 0 or Ht <= 0:
        return None
    return (X, Y, Wd, Ht)


# --------------------------------------------------------------------------------------------- checks
def requests_for(exp, plans: dict[str, ScenePlan], probes: dict[str, dict]) -> tuple[dict, dict]:
    """Crop requests per film frame for mouth and motion checks; returns (requests, index) where index maps
    (check, scene, key, frame) -> position in requests[frame]."""
    sx, sy = exp.width / exp.canvas[0], exp.height / exp.canvas[1]
    req: dict[int, list] = {}
    index: dict[tuple, int] = {}

    def add(kind, scene, key, film_frame, box):
        req.setdefault(film_frame, []).append(box)
        index[(kind, scene, key, film_frame)] = len(req[film_frame]) - 1

    for sc in exp.scenes:
        plan, probe = plans[sc.id], probes.get(sc.id)
        if probe is None:
            continue
        smap = _sample_map(probe, plan)
        for ln in sc.lines:
            ks = plan.mouth.get(ln.index, [])
            rows = [_char(smap[k], ln.who) for k in ks]
            affine = "foundry" in exp.library.get(ln.who, {})
            a_roi = mouth_geometry.local_roi([c for c in rows if c and c.get("visible") and c.get("face")]) if affine else None
            if affine and a_roi is None:
                continue
            roi = _mouth_roi(ks, smap, ln.who)
            if roi is None:
                continue
            for k in ks:
                c = _char(smap[k], ln.who)
                if not c or not c.get("visible") or not c.get("face"):
                    continue
                box = (mouth_geometry.output_bounds(a_roi, c["mouth_matrix"], sx, sy, exp.width, exp.height) if affine
                       else _out_box(_roi_box(roi, c), sx, sy, exp.width, exp.height))
                if box:
                    add("mouth", sc.id, ln.index, sc.offset_frames + k, box)
        for host in _rig_hosts(probe):
            for a, b in zip(plan.motion, plan.motion[1:]):
                ca, cb = _char(smap[a], host), _char(smap[b], host)
                if not (ca and cb and ca.get("visible") and cb.get("visible") and ca.get("body") and cb.get("body")):
                    continue
                ux0, uy0 = min(ca["body"][0], cb["body"][0]), min(ca["body"][1], cb["body"][1])
                ux1 = max(ca["body"][0] + ca["body"][2], cb["body"][0] + cb["body"][2])
                uy1 = max(ca["body"][1] + ca["body"][3], cb["body"][1] + cb["body"][3])
                box = _clip_box((ux0, uy0, ux1 - ux0, uy1 - uy0), sx, sy, exp.width, exp.height)
                if box:
                    for k in (a, b):
                        add("motion", sc.id, (host, a, b), sc.offset_frames + k, box)
                    for limb, lbox in moving_limbs(ca, cb).items():
                        lb = _clip_box(lbox, sx, sy, exp.width, exp.height)
                        if lb:
                            for k in (a, b):
                                add("limb", sc.id, (host, a, b, limb), sc.offset_frames + k, lb)
    return req, index


def moving_limbs(ca: dict, cb: dict) -> dict[str, tuple]:
    """Limbs whose own pose channels change by >= POSE_EPS between two samples -> union of their boxes in both."""
    if MOTION_REGION != "limb":
        return {}
    pa, pb, la, lb = ca.get("pose") or {}, cb.get("pose") or {}, ca.get("limbs") or {}, cb.get("limbs") or {}
    out = {}
    for limb, chans in LIMB_CHANNELS.items():
        if limb not in la or limb not in lb:
            continue
        eps = MECHANICAL_POSE_EPS if ca.get("kind") == "mechanical" else POSE_EPS
        if sum(abs(pa[k] - pb[k]) for k in chans if k in pa and k in pb) < eps:
            continue
        (x0, y0, w0, h0), (x1, y1, w1, h1) = la[limb], lb[limb]
        ux, uy = min(x0, x1), min(y0, y1)
        out[limb] = (ux, uy, max(x0 + w0, x1 + w1) - ux, max(y0 + h0, y1 + h1) - uy)
    return out


def _pair_change(ia: np.ndarray, ib: np.ndarray, factor: int | None = None, shift: tuple | None = None) -> tuple[float, tuple]:
    """(blurred, shift-aligned mean absolute change of two crops, the camera shift used).

    Body crops: integer downscale to ANALYSIS_H and a free +-ALIGN_PX integer shift search (A4-A8 value), then a
    quarter-pixel refinement of that shift (returned, not used for the body's value). Limb crops (A9 / NEW-A8-05): the
    body crop's downscale ``factor`` and exactly the body's refined ``shift``: camera motion is estimated once on the
    larger body region and applied to the limb, so a pan over a frozen frame is compensated on the limb too, while an
    arm that moves against a still body is not "aligned away". A9 calibration: a free integer search on the limb crop
    let 6 frozen_pan rigs pass; at the body's scale 4 (sub-pixel pan residue on sharp limb edges)."""
    h, w = min(ia.shape[0], ib.shape[0]), min(ia.shape[1], ib.shape[1])
    if factor is None:
        da, db = _blur(_area(ia[:h, :w], ANALYSIS_H)), _blur(_area(ib[:h, :w], ANALYSIS_H))
        value, (dy, dx) = aligned_mad_at(da, db)
        return value, _refine(da, db, dy, dx)
    # A9 review (P1 fail-open, P2 crash): a limb crop smaller than the downscale, or with no overlap at the body's
    # shift, cannot be measured. NaN = "not measured"; the caller then keeps the body value (never inf -> PASS).
    if h // max(1, int(factor)) < 3 or w // max(1, int(factor)) < 3:
        return math.nan, shift
    da, db = _blur(_area_by(ia[:h, :w], factor)), _blur(_area_by(ib[:h, :w], factor))
    v = _mad_subpixel(da, db, shift)
    return (v if math.isfinite(v) else math.nan), shift


SUBPIXEL_STEPS = (-0.5, -0.25, 0.0, 0.25, 0.5)


def _frac_shift(img: np.ndarray, fy: float, fx: float) -> np.ndarray:
    """out(y, x) = img(y - fy, x - fx), bilinear, for |fy|, |fx| <= 1 (edge pixels repeated)."""
    p = np.pad(img, 1, mode="edge")
    h, w = img.shape
    oy, ox = int(math.floor(fy)), int(math.floor(fx))
    ty, tx = fy - oy, fx - ox
    def at(y, x):
        return p[1 - y:1 - y + h, 1 - x:1 - x + w]
    return ((1 - ty) * (1 - tx) * at(oy, ox) + (1 - ty) * tx * at(oy, ox + 1)
            + ty * (1 - tx) * at(oy + 1, ox) + ty * tx * at(oy + 1, ox + 1))


def _mad_subpixel(a: np.ndarray, b: np.ndarray, shift: tuple) -> float:
    """Mean |a - b| at the (possibly fractional) shift (dy, dx): integer part as in aligned_mad, fractional part split
    symmetrically between a and b so both are interpolated alike."""
    dy, dx = shift
    iy, ix = int(round(dy)), int(round(dx))
    fy, fx = dy - iy, dx - ix
    if fy or fx:
        a, b = _frac_shift(a, -fy / 2, -fx / 2), _frac_shift(b, fy / 2, fx / 2)     # a(y + f/2) vs b(y - f/2)
    return aligned_mad_at(a, b, 0, (iy, ix))[0]


def _refine(a: np.ndarray, b: np.ndarray, dy: int, dx: int) -> tuple:
    best, at = math.inf, (float(dy), float(dx))
    for fy in SUBPIXEL_STEPS:
        for fx in SUBPIXEL_STEPS:
            d = _mad_subpixel(a, b, (dy + fy, dx + fx))
            if d < best:
                best, at = d, (dy + fy, dx + fx)
    return at


def _area_by(img: np.ndarray, f: int) -> np.ndarray:
    f = max(1, int(f))
    h, w = img.shape[0] // f * f, img.shape[1] // f * f
    return img[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)) if f > 1 else img


def body_factor(body_h: int) -> int:
    """The integer downscale _area applies to a body crop of this height."""
    return max(1, body_h // ANALYSIS_H)


def _clip_box(box, sx, sy, W, H):
    x, y, w, h = box
    X0, Y0 = max(0, int(math.floor(x * sx))), max(0, int(math.floor(y * sy)))
    X1, Y1 = min(W, int(math.ceil((x + w) * sx))), min(H, int(math.ceil((y + h) * sy)))
    if X1 - X0 < 8 or Y1 - Y0 < 8:
        return None
    return (X0, Y0, X1 - X0, Y1 - Y0)


def _rig_hosts(probe: dict) -> list[str]:
    hosts = [s["host"] for s in probe.get("sequences", []) if s.get("host")]
    return hosts + [s["host"] for s in probe.get("mechanicalRigs", []) if s.get("host") and s["host"] not in hosts]


def _mouth_roi(ks, smap, who):
    """Mouth ROI of one line: (centre offset from the face centre, size, centre offset from the mouth group's origin),
    all in FACE-WIDTH units, so it follows camera zooms and pans (the probe's boxes include the camera transform).

    A8 / NEW-A7-03: when the probe reports the mouth group's origin (``mouth_origin``: where the rig's mouth frame sits
    on screen; the rig redraws the mouth shape inside that group, so the origin does not move with the shape), the ROI
    is centred on that origin plus the line's median offset, frame by frame. Anchored to the face box only, the ROI
    slid off the mouth while a speaker leaned (mouth-to-face-box offset drifted ~0.03 face widths, ~7 px at 1080p)."""
    offs, ws, hs, org = [], [], [], []
    for k in ks:
        c = _char(smap[k], who)
        if c and c.get("visible") and c.get("face") and c.get("mouth") and c["face"][2] > 0:
            fx, fy, fw, fh = c["face"]
            mx, my, mw, mh = c["mouth"]
            offs.append(((mx + mw / 2 - (fx + fw / 2)) / fw, (my + mh / 2 - (fy + fh / 2)) / fw))
            ws.append(mw / fw)
            hs.append(mh / fw)
            if c.get("mouth_origin"):
                ox, oy = c["mouth_origin"]
                org.append(((mx + mw / 2 - ox) / fw, (my + mh / 2 - oy) / fw))
    if not offs:
        return None
    o = (float(np.median([p[0] for p in offs])), float(np.median([p[1] for p in offs])))
    oo = (float(np.median([p[0] for p in org])), float(np.median([p[1] for p in org]))) if org and len(org) == len(offs) else None
    return o, (max(ws) * 1.5, max(hs) * 2.0), oo


# A8 / NEW-A8-03: closed-mouth references are the lowest-opening quarter of the line's frames that are also within
# CLOSED_NEAR of the line's minimum opening (mieng is 0..1; 0.1 = a tenth of its range, the only value tried). The
# quarter alone could include half-open rest frames on lines without an early full closure, so identical mouth states
# were measured against different references (r 0.76 on a correctly animated line). "quarter": the A4-A8-slice-1 rule.
CLOSED_POLICY = "nearmin"
CLOSED_NEAR = 0.1
MOUTH_ANCHOR = "origin"   # "face": the A4-A7 face-box anchor (kept to reproduce earlier measurements in evidence)


def _roi_box(roi, c):
    """ROI box (composition pixels) of one frame for the ROI of ``_mouth_roi``."""
    (ox, oy), (rw, rh), oo = roi
    fx, fy, fw, fh = c["face"]
    if MOUTH_ANCHOR == "origin" and oo is not None and c.get("mouth_origin"):
        cx, cy = c["mouth_origin"][0] + oo[0] * fw, c["mouth_origin"][1] + oo[1] * fw
    else:
        cx, cy = fx + fw / 2 + ox * fw, fy + fh / 2 + oy * fw
    return (cx - rw * fw / 2, cy - rh * fw / 2, rw * fw, rh * fw)


def _bilinear(img: np.ndarray, h: int, w: int) -> np.ndarray:
    """Resample to h x w (separable linear interpolation): every mouth crop is compared at one analysis size."""
    ys, xs = np.linspace(0, img.shape[0] - 1, h), np.linspace(0, img.shape[1] - 1, w)
    tmp = np.array([np.interp(xs, np.arange(img.shape[1]), row) for row in img])
    return np.array([np.interp(ys, np.arange(img.shape[0]), col) for col in tmp.T]).T


def check_mouth(exp, plans, probes, crops, index, probe_errors: dict[str, str]) -> dict:
    sx = exp.width / exp.canvas[0]
    sy = exp.height / exp.canvas[1]
    lines, statuses = [], []
    for sc in exp.scenes:
        for ln in sc.lines:
            base = {"scene": sc.id, "who": ln.who, "text": ln.text[:50]}
            if ln.narrator:
                lines.append({**base, "status": "NOT_APPLICABLE", "reason": "narrator (no on-screen mouth)"})
                continue
            if sc.id in probe_errors:
                lines.append({**base, "status": "UNVERIFIED", "reason": probe_errors[sc.id]})
                continue
            probe, plan = probes[sc.id], plans[sc.id]
            seq = next((s for s in probe.get("sequences", []) if s.get("host") == ln.who), None)
            problems = []
            if seq is None:
                lines.append({**base, "status": "FAIL", "problems": [f"no rig for {ln.who!r} in the composition"]})
                continue
            step = next((st for st in seq["steps"] if st["name"] == "speakCues" and st.get("sound") == ln.clip_src
                         and abs(st["start"] - ln.rel_start) <= 0.02), None)
            if step is None:
                problems.append(f"no speakCues step of {ln.who!r} plays this line's cues ({ln.clip_src}) at {ln.rel_start:.2f} s")
            smap = _sample_map(probe, plan)
            ks = plan.mouth.get(ln.index, [])
            pts = [(k, _char(smap[k], ln.who)) for k in ks]
            usable = [(k, c) for k, c in pts if (("mouth", sc.id, ln.index, sc.offset_frames + k) in index)]
            visible = [c for _, c in pts if c and c.get("visible")]
            roi = _mouth_roi(ks, smap, ln.who)
            if not visible:
                entry = {**base, "status": "NOT_APPLICABLE" if not problems else "FAIL", "reason": "speaker not visible during the line", "problems": problems}
                lines.append(entry)
                continue
            affine = "foundry" in exp.library.get(ln.who, {})
            a_roi = mouth_geometry.local_roi(visible) if affine else None
            if affine and a_roi is None:
                lines.append({**base, "status": "FAIL" if problems else "UNVERIFIED", "reason": "Foundry mouth transform is missing or invalid", "problems": problems})
                continue
            faces = [c["face"][2] for c in visible if c.get("face")]
            fw_min = min(faces) if faces else 0.0
            pixel_size = (mouth_geometry.minimum_size(a_roi, visible, sx, sy) if affine
                          else (0, 0) if roi is None else (roi[1][0] * fw_min * sx, roi[1][1] * fw_min * sx))
            if roi is None or pixel_size[0] < MIN_ROI_PX or pixel_size[1] < MIN_ROI_PX / 2:
                size = None if roi is None else f"{pixel_size[0]:.0f}x{pixel_size[1]:.0f} px"
                lines.append({**base, "status": "FAIL" if problems else "UNVERIFIED", "reason": f"mouth too small to measure ({size})", "problems": problems})
                continue
            if len(usable) < MIN_MOUTH_SAMPLES:
                lines.append({**base, "status": "FAIL" if problems else "UNVERIFIED",
                              "reason": f"only {len(usable)} measurable frame(s) (mouth out of frame or in a transition)", "problems": problems})
                continue
            m_all = [c["mieng"] for _, c in usable]
            fw = [float(c["face"][2]) if c.get("face") else 0.0 for _, c in usable]
            ts_all = [k for k, _ in usable]
            imgs = [crops[sc.offset_frames + k][index[("mouth", sc.id, ln.index, sc.offset_frames + k)]] for k, _ in usable]
            if affine:
                ww, hh = max(1, int(pixel_size[0])), max(1, int(pixel_size[1]))
                imgs = [mouth_geometry.rectify(img, mouth_geometry.output_bounds(a_roi, c["mouth_matrix"], sx, sy, exp.width, exp.height),
                                              c["mouth_matrix"], a_roi, (hh, ww), sx, sy) for img, (_, c) in zip(imgs, usable)]
            else:
                hh, ww = min(i.shape[0] for i in imgs), min(i.shape[1] for i in imgs)
                imgs = [_bilinear(i, hh, ww) for i in imgs]          # legacy calibrated face-width normalization
            closed = list(np.argsort(m_all)[: max(2, len(m_all) // 4)])
            if CLOSED_POLICY == "nearmin":
                lo = min(m_all)
                near = [i for i in closed if m_all[i] <= lo + CLOSED_NEAR]
                closed = near if len(near) >= 2 else list(np.argsort(m_all)[:2])
            # v(t): difference from the NEAREST-IN-TIME closed-mouth frame AT A SIMILAR SCALE (face width within
            # MOUTH_SCALE_TOL), after the best +-MOUTH_ALIGN_PX shift. Slow drift (head bob, camera pan, ROI rounding) is
            # mostly removed; a mouth opening is not a translation. A frame of a fast camera push has no reference at its
            # scale (resampling a 243 px face is not comparable with a 454 px one: NEW-A5-03) and is left out.
            keep, v, unmatched = [], [], 0
            for i in range(len(imgs)):
                refs = [c for c in closed if c != i and fw[i] > 0 and abs(fw[c] / fw[i] - 1) <= MOUTH_SCALE_TOL]
                if not refs:
                    unmatched += 1
                    continue
                j = min(refs, key=lambda c: abs(ts_all[c] - ts_all[i]))
                keep.append(i)
                v.append(aligned_mad(imgs[i], imgs[j], MOUTH_ALIGN_PX))
            m = [m_all[i] for i in keep]
            ts = [ts_all[i] for i in keep]
            usable = [usable[i] for i in keep]
            if len(m) < MIN_MOUTH_SAMPLES:
                lines.append({**base, "status": "FAIL" if problems else "UNVERIFIED", "problems": problems,
                              "reason": f"only {len(m)} frame(s) have a closed-mouth reference at the same camera scale ({unmatched} left out)"})
                continue
            order = np.argsort(m)
            r = _pearson(m, v)
            third = max(2, len(m) // 3)
            contrast = float(np.mean([v[i] for i in order[-third:]]) - np.mean([v[i] for i in order[:third]]))
            spread = float(max(m) - min(m))
            cues = read_cues(sc.evidence / f"{Path(ln.clip_src or '').stem.replace('-', '_')}.cues.js") if ln.clip_src else None
            cue_link = None
            if cues:
                def shape(t):
                    rel = t - ln.rel_start
                    return next((c["value"] for c in cues.get("mouthCues", []) if c["start"] <= rel < c["end"]), None)
                op = [c["mieng"] for k, c in usable if shape(k / exp.fps) in OPEN_SHAPES]
                cl = [c["mieng"] for k, c in usable if shape(k / exp.fps) == "X"]
                if op and cl:
                    cue_link = round(float(np.mean(op) - np.mean(cl)), 3)
            if spread < MOUTH_MIENG_SPREAD:
                problems.append(f"the rig's mouth channel barely moves during the line (spread {spread:.2f}): the DOM does not follow the cues")
            if cue_link is not None and cue_link <= 0:
                problems.append(f"mouth channel is not more open on open cue shapes than on rest (X) shapes ({cue_link})")
            if r < MOUTH_R_MIN:
                problems.append(f"rendered mouth does not follow the rig (r={r:.2f} < {MOUTH_R_MIN})")
            if contrast < MOUTH_CONTRAST_MIN:
                problems.append(f"rendered open/closed mouth contrast {contrast:.2f} < {MOUTH_CONTRAST_MIN} grey levels")
            lines.append({**base, "status": "FAIL" if problems else "PASS", "basis": "mouth-local affine" if affine else "legacy face-width", "samples": len(usable), "r": round(r, 3), "contrast": round(contrast, 2),
                          "mieng_spread": round(spread, 3), "cue_dom_link": cue_link, "scale_unmatched": unmatched, "series": {"t": [round(k / exp.fps, 3) for k in ts], "mieng": [round(x, 3) for x in m],
                                     "chum": [round(float((c.get("pose") or {}).get("chum", 0)), 3) for _, c in usable],
                                     "cuoi": [round(float((c.get("pose") or {}).get("cuoi", 0)), 3) for _, c in usable],
                                     "v": [round(x, 3) for x in v], "face_w": [round(float(c["face"][2]), 1) if c.get("face") else None for _, c in usable]}, "roi_px": [int(ww), int(hh)], "problems": problems})
    statuses = [x["status"] for x in lines]
    if not lines:
        return {"status": "NOT_APPLICABLE", "reason": "no spoken lines", "lines": []}
    status = "FAIL" if "FAIL" in statuses else ("UNVERIFIED" if "UNVERIFIED" in statuses else ("PASS" if "PASS" in statuses else "NOT_APPLICABLE"))
    return {"status": status, "lines": lines, "thresholds": {"r_min": MOUTH_R_MIN, "contrast_min": MOUTH_CONTRAST_MIN, "min_roi_px": MIN_ROI_PX}}


STILL_EPS = 3.0       # pose change below this between two samples: the composition holds the rig still (idle drift)


def _ranks(x: np.ndarray) -> np.ndarray:
    order = np.argsort(x, kind="mergesort")
    r = np.empty(len(x))
    r[order] = np.arange(len(x))
    for v in np.unique(x):                      # average ranks for ties
        m = x == v
        r[m] = r[m].mean()
    return r


def motion_stats(pairs: list[dict]) -> dict:
    """Statistics of one rig's (pose change, rendered change) sample pairs (A5 / NEW-A5-02)."""
    dom = np.array([p["dom"] for p in pairs], float)
    ren = np.array([p["rendered"] for p in pairs], float)
    moved, still = ren[dom >= POSE_EPS], ren[dom < STILL_EPS]
    rho = None
    if len(pairs) >= 4 and dom.std() > 0 and ren.std() > 0:
        rho = round(float(np.corrcoef(_ranks(dom), _ranks(ren))[0, 1]), 3)
    return {"a4_peak": round(float(moved.max()), 3) if moved.size else None, "a4_mean": round(float(moved.mean()), 3) if moved.size else None,
            "rho": rho, "contrast": round(float(np.median(moved) - np.median(still)), 3) if moved.size and still.size else None,
            "moved": int(moved.size), "still": int(still.size), "pairs": len(pairs)}


def check_motion(exp, plans, probes, crops, index, probe_errors) -> dict:
    scenes = []
    for sc in exp.scenes:
        if sc.id in probe_errors:
            scenes.append({"scene": sc.id, "status": "UNVERIFIED", "reason": probe_errors[sc.id]})
            continue
        probe, plan = probes[sc.id], plans[sc.id]
        smap = _sample_map(probe, plan)
        chars = []
        for host in _rig_hosts(probe):
            eps = MECHANICAL_POSE_EPS if any(r.get("host") == host for r in probe.get("mechanicalRigs", [])) else POSE_EPS
            pairs = []
            for a, b in zip(plan.motion, plan.motion[1:]):
                key = ("motion", sc.id, (host, a, b), sc.offset_frames + a)
                if key not in index:
                    continue
                pa, pb = _char(smap[a], host)["pose"] or {}, _char(smap[b], host)["pose"] or {}
                common = (set(pa) & set(pb)) - IGNORE_CHANNELS
                dom = float(sum(abs(pa[k] - pb[k]) for k in common))
                ia = crops[sc.offset_frames + a][index[key]]
                ib = crops[sc.offset_frames + b][index[("motion", sc.id, (host, a, b), sc.offset_frames + b)]]
                body, bshift = _pair_change(ia, ib)
                bf = body_factor(min(ia.shape[0], ib.shape[0]))
                limbs = {}
                for limb in LIMB_CHANNELS:
                    ka, kb = (("limb", sc.id, (host, a, b, limb), sc.offset_frames + k) for k in (a, b))
                    if ka in index and kb in index:
                        v = _pair_change(crops[ka[3]][index[ka]], crops[kb[3]][index[kb]], bf, bshift)[0]
                        if math.isfinite(v):                    # unmeasurable limb crop: the body value stands
                            limbs[limb] = round(v, 3)
                rendered = max([body, *limbs.values()])
                pairs.append({"t": [round(a / exp.fps, 2), round(b / exp.fps, 2)], "dom": round(dom, 3), "rendered": round(rendered, 3),
                              **({"body": round(body, 3), "limbs": limbs} if limbs else {})})
            if not pairs:
                chars.append({"host": host, "status": "NOT_APPLICABLE", "reason": "not visible outside transitions"})
                continue
            top = max(p["dom"] for p in pairs)
            if top < eps:
                chars.append({"host": host, "status": "NOT_APPLICABLE", "reason": f"static by authoring (max pose change {top:.2f})", "pairs": len(pairs)})
                continue
            moved = [p["rendered"] for p in pairs if p["dom"] >= eps]          # pairs the composition moves this rig in
            peak, mean = float(max(moved)), float(np.mean(moved))
            stats = motion_stats(pairs)
            follows = stats["rho"] is not None and len(pairs) >= MOTION_RHO_PAIRS and stats["rho"] >= MOTION_RHO_MIN
            ok = peak >= MOTION_PEAK_MIN and (mean >= MOTION_MEAN_MIN or follows)
            chars.append({"host": host, "status": "PASS" if ok else "FAIL", "moved_pairs": len(moved), "rendered_peak": round(peak, 3),
                          "rendered_mean": round(mean, 3), "rendered_median": round(float(np.median(moved)), 3),
                          "rho": stats["rho"], "contrast": stats["contrast"], "pairs": pairs,
                          **({} if ok else {"problems": [f"{host!r} moves in the composition but the rendered body barely changes "
                                                         f"(peak {peak:.2f} < {MOTION_PEAK_MIN}, or mean {mean:.2f} < {MOTION_MEAN_MIN} grey levels and rank correlation "
                                                         f"with the pose {stats['rho']} < {MOTION_RHO_MIN} "
                                                         f"over {len(moved)} pairs)"]})})
        st = [c["status"] for c in chars]
        status = "FAIL" if "FAIL" in st else ("UNVERIFIED" if "UNVERIFIED" in st else ("PASS" if "PASS" in st else "NOT_APPLICABLE"))
        scenes.append({"scene": sc.id, "status": status, "characters": chars, **({"reason": "intentionally static shot"} if status == "NOT_APPLICABLE" else {})})
    st = [s["status"] for s in scenes]
    status = "FAIL" if "FAIL" in st else ("UNVERIFIED" if "UNVERIFIED" in st else ("PASS" if "PASS" in st else "NOT_APPLICABLE"))
    return {"status": status, "scenes": scenes, "thresholds": {"peak_min": MOTION_PEAK_MIN, "mean_min": MOTION_MEAN_MIN, "rho_min": MOTION_RHO_MIN, "rho_pairs": MOTION_RHO_PAIRS, "pose_eps": POSE_EPS, "mechanical_pose_eps": MECHANICAL_POSE_EPS, "align_px": ALIGN_PX}}


def check_continuity(exp, probes, probe_errors) -> dict:
    from . import foundry
    from .worldverify import check_mechanical

    problems, cast, digests = [], {}, {}
    for sc in exp.scenes:
        for f in ("character.slim.js", "gsap.min.js"):
            p = sc.evidence / f
            if p.is_file():
                digests.setdefault(f, set()).add(hashlib.sha256(p.read_bytes()).hexdigest())
        if sc.id in probe_errors:
            continue
        expected_world = getattr(sc, "world", None)
        actual_world = probes[sc.id].get("world")
        if expected_world:
            if not isinstance(actual_world, dict) or actual_world.get("selection") != expected_world:
                problems.append(f"{sc.id}: Foundry environment differs from its pinned selection")
            elif not isinstance(actual_world.get("definition"), dict):
                problems.append(f"{sc.id}: no observed Foundry environment definition")
            else:
                try:
                    digest = foundry.definition_digest(actual_world["definition"], f"{sc.id}.environment")
                    if digest != expected_world["assetDigest"]:
                        problems.append(f"{sc.id}: Foundry environment geometry differs from its asset digest")
                except AetherError as exc:
                    problems.append(str(exc))
        elif actual_world is not None:
            problems.append(f"{sc.id}: unexpected Foundry environment")
        problems.extend(check_mechanical(sc, probes[sc.id]))
        rigs = {s["host"]: s["rig"] for s in probes[sc.id].get("sequences", []) if s.get("host")}
        # A8 / NEW-A8-04: a cast member with no action steps has no timeline sequence; the probe's rig registry
        # (characters/pets created on the page) still shows it. A sequence's rig, where present, is the identity used.
        for r in probes[sc.id].get("rigs") or []:
            if r.get("host"):
                rigs.setdefault(r["host"], r.get("rig"))
        observed_foundry = {}
        for r in probes[sc.id].get("foundryRigs") or []:
            host = r.get("host")
            if host in observed_foundry:
                problems.append(f"{sc.id}: duplicate Foundry creation for {host!r}")
            observed_foundry[host] = r
            if host:
                rigs.setdefault(host, r.get("rig"))
        for name, c in sc.cast.items():
            entry = cast.setdefault(name, {"rig": c["rig"], "voice": c["voice"], "scenes": []})
            entry["scenes"].append(sc.id)
            lib = exp.library.get(name, {})
            want = foundry.identity(lib)
            if "foundry" in lib:
                pin = getattr(sc, "appearances", {}).get(name, lib["foundry"])
                actual = observed_foundry.get(name)
                definition = pin["definition"]
                expected_definition = definition["base"] if pin["kind"] == "visual" else definition
                expected_selection = definition["selection"] if pin["kind"] == "visual" else None
                if actual is None:
                    problems.append(f"{sc.id}: {name!r} has no observed Foundry factory creation")
                elif (actual.get("definition") != expected_definition
                      or actual.get("selection") != expected_selection):
                    problems.append(f"{sc.id}: {name!r} Foundry identity/wardrobe differs from its pinned definition")
                if name not in rigs:
                    problems.append(f"{sc.id}: {name!r} has no rig in the rendered composition")
                elif actual and rigs[name] != actual.get("rig"):
                    problems.append(f"{sc.id}: {name!r} sequence uses another Foundry rig")
                continue
            if name in observed_foundry:
                problems.append(f"{sc.id}: {name!r} unexpectedly uses a Foundry factory for a legacy identity")
            if want == "narrator":
                if name in rigs:
                    problems.append(f"{sc.id}: narrator {name!r} has an on-screen rig")
                continue
            if name not in rigs:
                problems.append(f"{sc.id}: {name!r} has no rig in the rendered composition")
            elif rigs[name] != want:
                problems.append(f"{sc.id}: {name!r} is drawn with rig {rigs[name]!r}, the library says {want!r}")
        for host in set(rigs) - set(sc.cast):
            problems.append(f"{sc.id}: unexpected rig host {host!r}")
        for host in set(observed_foundry) - set(sc.cast):
            problems.append(f"{sc.id}: unexpected Foundry rig host {host!r}")
    for f, d in digests.items():
        if len(d) > 1:
            problems.append(f"{f} differs between scenes ({len(d)} versions)")
    if probe_errors:
        return {"status": "FAIL" if problems else "UNVERIFIED", "reason": "; ".join(sorted(set(probe_errors.values()))), "problems": problems}
    return {"status": "FAIL" if problems else "PASS", "cast": cast, "recurring": [n for n, c in cast.items() if len(c["scenes"]) > 1],
            "problems": problems, "scope": "DOM rig identity and observed Foundry definitions per scene + runtime bundle digest; voices bound by speech keys (timeline)"}


def check_captions(exp, plans, probes, probe_errors) -> dict:
    words = lambda s: re.findall(r"[\w']+", s.lower())
    rows, problems, applicable = [], [], False
    for sc in exp.scenes:
        if not sc.captions:
            continue
        applicable = True
        if sc.id in probe_errors:
            return {"status": "UNVERIFIED", "reason": probe_errors[sc.id]}
        plan, probe = plans[sc.id], probes[sc.id]
        smap = _sample_map(probe, plan)
        for ln in sc.lines:
            k = plan.caption.get(ln.index)
            if k is None:
                continue
            cap = smap[k].get("caption")
            t = k / exp.fps
            speaking = [o for o in sc.lines if o.rel_start <= t <= o.rel_end]
            ok = bool(cap and cap.get("visible") and cap.get("opacity", 0) > 0.5 and cap.get("text")
                      and any(set(words(cap["text"])) <= set(words(o.text)) for o in speaking))
            rows.append({"scene": sc.id, "t": round(t, 2), "caption": (cap or {}).get("text"), "ok": ok})
            if not ok:
                problems.append(f"{sc.id} {t:.2f} s: caption {(cap or {}).get('text')!r} is not part of the line(s) spoken then")
    if not applicable:
        return {"status": "NOT_APPLICABLE", "reason": "no scene burns in captions"}
    return {"status": "FAIL" if problems else "PASS", "samples": rows[:40], "problems": problems[:20],
            "limitation": "DOM caption state only: pixel legibility of burned-in captions is not measured"}
