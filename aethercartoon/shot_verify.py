"""C6 independently checked subject envelopes and raster correspondence.

Envelope checks report instrumented geometry separately from decoded-pixel
comparisons. Neither is an independent editorial/pacing judgment.
"""
from __future__ import annotations

import math
import numpy as np

from .config import AetherError
from .project_schema import canonical, sha
from .shot_plan import sample_frames


def _rect(value):
    if not isinstance(value, list) or len(value) != 4:
        return None
    if any(type(n) not in (int, float) or not math.isfinite(n) for n in value) or min(value[2:]) <= 0:
        return None
    return value


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[0]+a[2], b[0]+b[2]) and max(a[1], b[1]) < min(a[1]+a[3], b[1]+b[3])


def check_geometry(plan: dict, final_context: dict, trace: dict) -> dict:
    if plan['status'] != 'PENDING_GEOMETRY':
        raise AetherError('SHOT_PLAN_NOT_EXECUTABLE')
    source = plan['source_context']
    for key in ('scene_id', 'canvas', 'fps', 'frames', 'semantic_sha256', 'catalog_sha256'):
        if source[key] != final_context[key]:
            raise AetherError('SHOT_COMPILED_INPUT_CHANGED: ' + key)
    if plan['cameraTrack'] != final_context['cameraTrack']:
        raise AetherError('SHOT_COMPILED_CAMERA_MISMATCH')
    if (trace.get('composition') != source['scene_id'] or
            [trace.get('width'), trace.get('height')] != source['canvas'] or not trace.get('ok')):
        raise AetherError('SHOT_TRACE_SCENE_OR_ASPECT_MISMATCH')
    fps = source['fps']
    expected = sample_frames(plan)
    rows = trace.get('samples', [])
    if len(rows) != len(expected) or any(abs(row.get('t', -1)-frame/fps) > 1e-5 for row, frame in zip(rows, expected)):
        raise AetherError('SHOT_TRACE_SAMPLE_COVERAGE')
    width, height = source['canvas']
    # Physical safe margins and a bottom caption reserve. The latter is checked
    # against faces/actions, not just caption metadata. Native body envelopes
    # include feet; captions may not obscure requested essential action either.
    margin_x, margin_y, caption_top = width*.025, height*.025, height*.85
    findings, warnings, checked, previous_order = [], [], 0, {}
    samples = []
    for frame, sample in zip(expected, rows):
        shot = next(s for s in plan['shots'] if s['start_frame'] <= frame < s['end_frame'])
        actors = sample.get('framing')
        if not isinstance(actors, list) or len({a.get('host') for a in actors}) != len(actors):
            raise AetherError('SHOT_TRACE_MISSING_OR_DUPLICATE_ACTORS')
        by_id = {a.get('host'):a for a in actors}
        caption = sample.get('caption')
        capbox = _rect(caption.get('box')) if caption and caption.get('visible') else None
        if caption and caption.get('visible') and capbox is None:
            findings.append({'code':'CAPTION_BOUNDS_UNVERIFIED', 'frame':frame, 'shot':shot['id']})
        if capbox and (capbox[0] < margin_x or capbox[0]+capbox[2] > width-margin_x or capbox[1]+capbox[3] > height-margin_y):
            findings.append({'code':'CAPTION_CLIPPED', 'frame':frame, 'shot':shot['id']})
        required = []
        for who in shot['subjects']+shot.get('occluded',[]):
            actor = by_id.get(who)
            box = _rect((actor or {}).get('regions', {}).get(shot['region']))
            if not actor or actor.get('visible') is not True or box is None:
                findings.append({'code':'REQUIRED_SUBJECT_UNMEASURABLE', 'frame':frame, 'shot':shot['id'], 'actor':who})
                continue
            checked += 1
            x, y, w, h = box
            if x < margin_x or y < margin_y or x+w > width-margin_x or y+h > height-margin_y:
                findings.append({'code':'REQUIRED_SUBJECT_CLIPPED', 'frame':frame, 'shot':shot['id'], 'actor':who})
            if capbox and (y+h > caption_top or _overlap(box, capbox)):
                findings.append({'code':'CAPTION_SAFE_ZONE_CONFLICT', 'frame':frame, 'shot':shot['id'], 'actor':who})
            required.append({'actor':who, 'bounds':box, 'region':shot['region'],
                             **({'visibility':'occluded'} if who in shot.get('occluded',[]) else {})})
        for who in shot['offscreen']:
            actor = by_id.get(who)
            box = _rect((actor or {}).get('regions', {}).get('body'))
            if actor and actor.get('visible') is True and box and _overlap(box, [0,0,width,height]):
                findings.append({'code':'INTENDED_OFFSCREEN_SUBJECT_VISIBLE', 'frame':frame, 'shot':shot['id'], 'actor':who})
        # Preserve ordered subject priority. A measured ordering reversal is an
        # editorial warning, never presented as physically accurate eyeline.
        if len(required) >= 2:
            a,b = required[:2]
            pair = (a['actor'],b['actor'])
            order = 1 if a['bounds'][0] < b['bounds'][0] else -1
            if pair in previous_order and order != previous_order[pair]:
                warnings.append({'code':'MEASURED_SCREEN_ORDER_FLIP', 'frame':frame, 'shot':shot['id']})
            previous_order[pair] = order
        samples.append({'frame':frame, 'shot':shot['id'], 'required':required})
    return {'schema_version':1, 'status':'FAIL' if findings else 'PASS', 'basis':'instrumented native bounds; pixels checked separately',
            'plan_sha256':sha(canonical(plan)), 'composition_sha256':final_context['composition_sha256'],
            'trace_sha256':sha(canonical(trace, 32*1024*1024)), 'checked_subject_samples':checked,
            'findings':findings, 'warnings':warnings, 'samples':samples,
            'limits':['Native envelopes are conservative, not semantic object masks',
                      'Occlusion, silhouette recognition and eyeline quality are not inferred from bounding boxes',
                      'Independent human editorial judgment remains UNVERIFIED']}


def compare_pixels(reference: np.ndarray, actual: np.ndarray) -> dict:
    """Fixed-coordinate grayscale patch oracle; no alignment search or resizing.

    Calibrate the disclosed limits using actual positive/negative controls before
    claiming any media qualification. This does not replace A's media gates.
    """
    if reference.shape != actual.shape or reference.ndim != 2 or min(reference.shape) < 10:
        raise AetherError('SHOT_PIXEL_SHAPE_OR_SIZE')
    if not np.isfinite(reference).all() or not np.isfinite(actual).all():
        raise AetherError('SHOT_PIXEL_NONFINITE')
    delta = np.abs(reference.astype(float)-actual.astype(float))
    mae, p95 = float(delta.mean()), float(np.percentile(delta,95))
    contrast = float(np.std(reference))
    return {'status':'UNVERIFIED' if contrast < 8 else 'PASS' if mae <= 10 and p95 <= 35 else 'FAIL',
            'mae':round(mae,4), 'p95':round(p95,4), 'reference_std':round(contrast,4),
            'limits':{'mae_max':10, 'p95_max':35, 'reference_std_min':8}}
