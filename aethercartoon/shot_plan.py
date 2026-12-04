"""C6 deterministic world-shot proposals. No provider, synthesis or rendering.

Only finite pinned camera profiles are lowered. A proposal remains pending until
the final compiled composition and its pixels have been checked separately.
"""
from __future__ import annotations

import copy
from fractions import Fraction

from . import schema as S
from .config import AetherError
from .project_schema import canonical, digest, fields, ident, ids, sha, text
from .foundry import validate_camera_track, validate_environment

VERSION = 1
INTENTS = {"static", "establishing", "wide", "two_shot", "medium", "close_up",
           "reaction", "insert", "over_shoulder", "tracking", "pan", "zoom_in",
           "zoom_out", "arc", "tilt_up", "tilt_down"}
PROFILES = {"static": None, "establishing": None, "wide": None, "two_shot": None,
            "pan": "lateral_reveal", "zoom_in": "dolly_in", "zoom_out": "dolly_out",
            "arc": "arc_reveal", "tilt_up": "tilt_up", "tilt_down": "tilt_down",
            "tracking": "follow_mark"}
ROW_KEYS = ("id start_frame end_frame intent subjects offscreen region lighting "
            "transition easing axis_side screen_direction rationale")


def milliseconds(frame: int, fps: int) -> int:
    """One shared boundary map: less than 1 ms early, never overlapping ticks."""
    return frame * 1000 // fps


def fallback_digest(catalog_sha: str, request_sha: str, shot_id: str) -> str:
    return sha(canonical({"policy": "c6-world-wide-fallback-v1", "catalog": catalog_sha,
                          "request": request_sha, "shot": shot_id, "fallback": "wide"}))


def make_plan(catalog, request: dict, context: dict, *, approved_fallbacks=(), approved_warnings=()) -> dict:
    """Map an authored request to data for the real B119 camera compiler.

    Context comes from read-only inspection of A's actual compiled composition.
    Approval digests are supplied separately from model/authored proposal data.
    O(shots + events*shots), with 128 shots and 4096 events hard bounds.
    """
    fields(request, "schema_version scene_id canvas fps seed shots", "shot request")
    if S.integer(request["schema_version"], "shot request.schema_version") != VERSION:
        raise AetherError("SHOT_SCHEMA_VERSION")
    ident(request["scene_id"], "shot request.scene_id")
    if request["scene_id"] != context["scene_id"]:
        raise AetherError("SHOT_SCENE_MISMATCH")
    canvas = S.arr(request["canvas"], "shot canvas", min_len=2, max_len=2)
    for n in canvas:
        S.integer(n, "shot canvas", lo=360, hi=3840)
    fps = S.integer(request["fps"], "shot fps", lo=15, hi=60)
    seed = S.integer(request["seed"], "shot seed", lo=0, hi=2**32-1)
    if canvas != context["canvas"] or fps != context["fps"]:
        raise AetherError("SHOT_ASPECT_OR_FPS_MISMATCH")
    frames = S.integer(context["frames"], "compiled frame count", lo=1, hi=fps * 120)
    environment = validate_environment(context["environment"], "compiled environment")
    catalog.environment(environment, marks=[], props=[])
    if context["catalog_sha256"] != catalog.sha256:
        raise AetherError("SHOT_CATALOG_STALE")
    digest(context["composition_sha256"], "compiled composition digest")
    known = set(ids(context["actors"], "compiled actors"))
    events = S.arr(context["events"], "compiled events", max_len=4096)
    request_sha = sha(canonical(request))
    approved = {digest(d, "fallback approval") for d in approved_fallbacks}
    result, native, warnings, missing, used_approvals = [], [], [], [], set()
    end, seen, prior = 0, set(), None
    for i, original in enumerate(S.arr(request["shots"], "shots", min_len=1, max_len=128)):
        p = f"shots[{i}]"
        fields(original, ROW_KEYS, p)
        row = copy.deepcopy(original)
        key = ident(row["id"], p + ".id")
        if key in seen:
            S.fail(p + ".id", "duplicate shot ID")
        seen.add(key)
        start = S.integer(row["start_frame"], p + ".start_frame", lo=0, hi=frames)
        stop = S.integer(row["end_frame"], p + ".end_frame", lo=1, hi=frames)
        if start != end or stop <= start:
            S.fail(p, "shots must cover the timeline in order, without gaps or overlaps")
        end = stop
        intent = S.string(row["intent"], p + ".intent")
        if intent not in INTENTS:
            S.fail(p + ".intent", "unknown declarative shot intent")
        subjects = ids(row["subjects"], p + ".subjects")
        offscreen = ids(row["offscreen"], p + ".offscreen")
        if not (set(subjects) | set(offscreen)) <= known or set(subjects) & set(offscreen):
            S.fail(p, "unknown or conflicting on/offscreen subjects")
        if intent == "two_shot" and len(subjects) != 2:
            S.fail(p, "two_shot needs exactly two ordered subjects")
        if row["region"] not in ("face", "body", "action"):
            S.fail(p + ".region", "requires face, body or action bounds")
        if row["lighting"] != environment["lighting"]:
            S.fail(p + ".lighting", "requires the compiled native lighting selection")
        fields(row["transition"], "kind frames", p + ".transition")
        transition_frames = S.integer(row["transition"]["frames"], p + ".transition.frames", lo=0)
        if row["transition"]["kind"] != "cut" or transition_frames != 0:
            S.fail(p + ".transition", "world shot bridge supports explicit cuts; blends require another qualified adapter")
        for field in ("axis_side", "screen_direction"):
            S.integer(row[field], p + "." + field, lo=-1, hi=1)
            if prior and row[field] * prior[field] < 0:
                warnings.append({"code": "AXIS_CROSSING" if field == "axis_side" else "SCREEN_DIRECTION_FLIP", "shot": key})
        text(row["rationale"], p + ".rationale", 2000)
        if intent not in PROFILES:
            approval = fallback_digest(catalog.sha256, request_sha, key)
            if approval not in approved:
                missing.append({"shot": key, "code": "WORLD_FRAMING_UNSUPPORTED", "intent": intent,
                                "available_fallback": "wide", "approval_sha256": approval})
                row["native_preset"] = None
                result.append(row)
                prior = row
                continue
            used_approvals.add(approval)
            warnings.append({"code": "APPROVED_WIDE_FALLBACK", "shot": key, "requested": intent, "approval_sha256": approval})
            row["intent"] = "wide"
        profile_id = PROFILES[row["intent"]]
        if row['intent'] == 'pan':
            candidates = sorted(('lateral_reveal', 'parallax_dolly'))
            profile_id = candidates[int(sha(canonical([seed, key, catalog.sha256])), 16) % len(candidates)]
        if row["easing"] != ("native" if profile_id else "none"):
            S.fail(p + ".easing", "requires native easing for motion or none for a static hold")
        row["native_preset"] = None
        if profile_id:
            profile = catalog.cameras.get(profile_id)
            if not profile or profile.get("engine") != "native_set":
                raise AetherError("SHOT_NATIVE_PROFILE_UNAVAILABLE")
            pin = {"id": profile_id, "digest": digest(profile["digest"], p + ".native_preset.digest")}
            end_ms = milliseconds(stop, fps)
            if stop == frames:
                end_ms = min(end_ms, context["duration_ms_floor"])
            entry = {"start": milliseconds(start, fps) / 1000,
                     "duration": (end_ms - milliseconds(start, fps)) / 1000,
                     "preset": pin}
            if profile_id == "follow_mark":
                if len(subjects) != 1:
                    S.fail(p + ".subjects", "tracking requires exactly one mechanical subject")
                entry["target"] = subjects[0]
            native.append(entry)
            row["native_preset"] = pin
        for event in events:
            if event["kind"] == "speech" and event["start"] < stop / fps and event["end"] > start / fps:
                if event["who"] not in set(subjects) | set(offscreen):
                    S.fail(p, "active speaker needs an explicit onscreen or offscreen policy")
                if profile_id:
                    warnings.append({"code": "CAMERA_MOVES_DURING_SPEECH", "shot": key, "actor": event["who"]})
        result.append(row)
        prior = row
    if end != frames:
        raise AetherError("SHOT_TIMELINE_INCOMPLETE")
    if approved - used_approvals:
        raise AetherError("SHOT_UNUSED_OR_STALE_APPROVAL")
    validate_camera_track(native, "cameraTrack", context["mechanical"])
    warning_approvals = {digest(d, 'warning approval') for d in approved_warnings}
    used = set()
    for warning in warnings:
        ack = sha(canonical({'policy':'c6-warning-v1', 'catalog':catalog.sha256,
                            'request':request_sha, 'warning':warning}))
        warning['acknowledgement_sha256'] = ack
        warning['acknowledged'] = ack in warning_approvals
        if warning['acknowledged']:
            used.add(ack)
    if warning_approvals - used:
        raise AetherError('SHOT_UNUSED_OR_STALE_WARNING_ACKNOWLEDGEMENT')
    body = {"schema_version": VERSION, "status": "MISSING_CAPABILITY" if missing else "PENDING_GEOMETRY",
            "request": copy.deepcopy(request), "approved_fallbacks": sorted(used_approvals),
            "approved_warnings": sorted(used),
            "request_sha256": request_sha, "catalog_sha256": catalog.sha256,
            "source_context": copy.deepcopy(context), "shots": result, "cameraTrack": native,
            "warnings": warnings, "missing": missing, "editorial_status": "UNVERIFIED",
            "timing_policy": "half-open integer frame intervals; native boundaries floored to integer milliseconds",
            "static_policy": "hold the previous native camera endpoint; default camera before the first move"}
    canonical(body)
    return body


def validate_receipt(plan: dict, catalog) -> None:
    if plan.get('adapter')=='native-flat-visibility-v1':
        from .flat_shot_context import visibility_plan
        rebuilt=visibility_plan(plan['request'],plan['source_context'])
        if plan['catalog_sha256']!=catalog.sha256 or canonical(rebuilt)!=canonical(plan):
            raise AetherError('SHOT_PLAN_RECEIPT_TAMPERED')
        return
    rebuilt = make_plan(catalog, plan['request'], plan['source_context'],
                        approved_fallbacks=plan['approved_fallbacks'], approved_warnings=plan['approved_warnings'])
    if canonical(rebuilt) != canonical(plan):
        raise AetherError('SHOT_PLAN_RECEIPT_TAMPERED')


def sample_frames(plan: dict) -> list[int]:
    """Every <= 1/4 second plus both sides of each half-open shot boundary."""
    fps, frames = plan["source_context"]["fps"], plan["source_context"]["frames"]
    points = set(range(0, frames, max(1, fps // 4))) | {frames - 1}
    for row in plan["shots"]:
        points.update((row["start_frame"], row["end_frame"] - 1))
    return sorted(points)


def frame_count(duration, fps: int) -> int:
    value = Fraction(str(duration)) * fps
    return (value.numerator + value.denominator - 1) // value.denominator
