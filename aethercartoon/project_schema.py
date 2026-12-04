"""C1 project artifact contract. Data only; no renderer/provider invocation."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Any

from .config import AetherError, Settings
from . import schema as S

VERSION = 1
MAX_BYTES = 2 * 1024 * 1024
MAX_NODES = 50_000
ID = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
SECRET_KEYS = {"api_key", "apikey", "password", "secret", "authorization", "access_token", "refresh_token", "credential", "credentials"}
FIELDS = {
    "brief": "concept genre audience language duration_seconds aspect fps style constraints sources mode provider_policy",
    "bible": "canon_revision cast setting timeline relationships facts world_rules unresolved_threads",
    "outline": "acts beats scenes",
    "scene-plan": "location_id story_time cast beats dialogue actions shots entering_state exiting_state estimated_seconds asset_refs",
    "cast": "characters",
    "shot-plan": "scene_id shots",
    "screenplay": "document compiler_version",
    "approval": "artifact_sha256 policy_version status reason reviewer timestamp",
    "run": "revision_sha256 stages provider usage dependencies status outputs verification",
}
STATES = ("DRAFT", "PLANNED", "VALIDATED", "APPROVED", "QUEUED", "RENDERING", "MEDIA_VERIFIED", "COMPLETE")
TERMINAL = frozenset({"FAILED", "CANCELLED", "BLOCKED", "COMPLETE"})


def ident(v, path):
    if not isinstance(v, str) or not ID.fullmatch(v) or v in RESERVED:
        S.fail(path, "expected portable lower-case symbolic ID (not a path or device name)")
    return v


def digest(v, path):
    if not isinstance(v, str) or not DIGEST.fullmatch(v):
        S.fail(path, "expected lowercase SHA-256")
    return v


def text(v, path, limit=16000):
    return S.string(v, path, min_len=1, max_len=limit)


def walk(v, depth=0, budget=None):
    if budget is None:
        budget = [MAX_NODES]
    budget[0] -= 1
    if budget[0] < 0 or depth > 32:
        S.fail("artifact", "JSON nesting/node limit exceeded")
    if type(v) is str:
        if len(v) > MAX_BYTES or any(ord(c) == 0 or 0xD800 <= ord(c) <= 0xDFFF for c in v):
            S.fail("artifact", "invalid Unicode or oversized text")
    elif type(v) is int:
        if abs(v) > (1 << 53) - 1:
            S.fail("artifact", "integer outside portable exact range")
    elif type(v) is float:
        if not math.isfinite(v):
            S.fail("artifact", "non-finite number")
    elif type(v) is list:
        for item in v:
            walk(item, depth + 1, budget)
    elif type(v) is dict:
        for k, item in v.items():
            if not isinstance(k, str) or k.lower().replace("-", "_") in SECRET_KEYS:
                S.fail("artifact", "invalid or credential-bearing key")
            walk(k, depth + 1, budget)
            walk(item, depth + 1, budget)
    elif v is not None and type(v) is not bool:
        S.fail("artifact", "not a JSON value")


def canonical(v, max_bytes=MAX_BYTES):
    walk(v)
    try:
        raw = json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (ValueError, UnicodeError, RecursionError) as e:
        raise AetherError("invalid canonical JSON") from e
    if len(raw) > max_bytes:
        S.fail("artifact", "byte limit exceeded")
    return raw


def decode(raw, max_bytes=MAX_BYTES):
    if not isinstance(raw, bytes) or len(raw) > max_bytes:
        S.fail("artifact", "byte limit exceeded")
    try:
        value = S.loads(raw.decode("utf-8"), "project JSON")
        walk(value)
        return value
    except (UnicodeError, RecursionError, OverflowError) as e:
        raise AetherError("invalid UTF-8/JSON nesting") from e


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fields(v, names, path):
    keys = set(names.split())
    return S.obj(v, path, allowed=keys, required=keys)


def ids(values, path):
    values = S.arr(values, path, max_len=4096)
    result = [ident(x, path) for x in values]
    if len(set(result)) != len(result):
        S.fail(path, "duplicate ID")
    return result


def records(values, path, names=None):
    values = S.arr(values, path, max_len=4096)
    seen = set()
    for row in values:
        S.obj(row, path, required={"id"})
        if names is not None:
            fields(row, "id " + names, path)
        key = ident(row["id"], path)
        if key in seen:
            S.fail(path, "duplicate ID " + key)
        seen.add(key)
    return values


def seconds(v, path):
    return S.number(v, path, lo=0, hi=86400)


def span(v, path):
    v = S.arr(v, path, min_len=2, max_len=2)
    a, b = [seconds(x, path) for x in v]
    if a >= b:
        S.fail(path, "time range must increase")
    return a, b


def graph(rows, path):
    """Kahn traversal, no recursive stack and no unresolved dependency."""
    pending = {r["id"]: set(ids(r["depends_on"], path)) for r in rows}
    keys = set(pending)
    if any(not deps <= keys for deps in pending.values()):
        S.fail(path, "unknown dependency")
    reverse = {key: [] for key in keys}
    for key, deps in pending.items():
        for dep in deps:
            reverse[dep].append(key)
    ready = sorted(k for k, deps in pending.items() if not deps)
    count = 0
    while ready:
        key = ready.pop()
        count += 1
        for child in reverse[key]:
            pending[child].remove(key)
            if not pending[child]:
                ready.append(child)
    if count != len(keys):
        S.fail(path, "cyclic dependency")


def shots(values, path, limit=86400):
    for row in records(values, path, "subjects framing time_seconds transition constraints rationale"):
        ids(row["subjects"], path)
        text(row["framing"], path, 128)
        _, end = span(row["time_seconds"], path)
        if end > limit:
            S.fail(path, "shot exceeds scene duration")
        text(row["transition"], path, 128)
        S.arr(row["constraints"], path, max_len=128)
        text(row["rationale"], path)


def portable_asset(ref, path, extensions):
    """C1 path syntax only; C5/C8 separately resolve and verify bytes in trusted roots."""
    S.string(ref, path, min_len=1, max_len=512)
    parts = ref.split("/")
    if any(not p or p in (".", "..") or p[-1] in ". " or
           not re.fullmatch(r"[a-zA-Z0-9._ -]+", p) or
           p.split(".")[0].lower() in (RESERVED | {"com0", "lpt0"})
           for p in parts):
        S.fail(path, "nonportable or escaping asset reference")
    from pathlib import PurePosixPath
    if PurePosixPath(ref).suffix.lower() not in extensions:
        S.fail(path, "unsupported asset type")


def validate_screenplay(document):
    from . import screenplay, assets
    S.obj(document, "document", allowed=screenplay.FILM_KEYS, required={"scenes"})
    if "library" in document:
        S.fail("document.library", "use resolved local library at C8; arbitrary library paths forbidden")
    plan = screenplay.parse(document, None, library=screenplay.load_library(Settings()))
    # Work with the normalised scene documents (including card logos and sounds).
    for scene in plan.scenes:
        for container, key, path in assets._image_refs(scene.upstream, scene.index):
            portable_asset(container[key], path, {".png", ".jpg", ".jpeg", ".webp", ".gif"})
        for container, key, path in assets._sound_refs(scene.upstream, scene.index):
            portable_asset(container[key], path, {".wav"})


def validate_data(kind, d):
    fields(d, FIELDS[kind], kind)
    if kind == "brief":
        for key in ("concept", "genre", "audience", "language", "style", "mode"):
            text(d[key], key)
        if type(d["mode"]) is not str or d["mode"] not in {"clip", "dialogue", "lesson", "short", "episode", "manual"}:
            S.fail("mode", "unsupported mode")
        span(d["duration_seconds"], "duration_seconds")
        aspect = S.arr(d["aspect"], "aspect", min_len=2, max_len=2)
        for n in aspect:
            S.integer(n, "aspect", lo=1, hi=8192)
        S.integer(d["fps"], "fps", lo=1, hi=120)
        S.arr(d["constraints"], "constraints", max_len=256)
        S.arr(d["sources"], "sources", max_len=256)
        fields(d["provider_policy"], "mode allow_external allow_billable", "provider_policy")
        if type(d["provider_policy"]["mode"]) is not str or d["provider_policy"]["mode"] not in {"manual", "replay", "fixture", "configured"}:
            S.fail("provider_policy.mode", "unknown mode")
        external = S.boolean(d["provider_policy"]["allow_external"], "allow_external")
        billable = S.boolean(d["provider_policy"]["allow_billable"], "allow_billable")
        if billable and not external:
            S.fail("provider_policy", "billable requires external opt-in")
        if d["provider_policy"]["mode"] != "configured" and (external or billable):
            S.fail("provider_policy", "offline mode cannot allow external calls")
    elif kind == "bible":
        S.integer(d["canon_revision"], "canon_revision", lo=1)
        for key in ("cast", "setting", "timeline", "relationships", "facts", "world_rules", "unresolved_threads"):
            records(d[key], key)
    elif kind == "outline":
        records(d["acts"], "acts")
        records(d["beats"], "beats")
        rows = records(d["scenes"], "scenes", "goal depends_on estimated_seconds")
        for r in rows:
            text(r["goal"], "goal")
            seconds(r["estimated_seconds"], "estimated_seconds")
        graph(rows, "scenes")
    elif kind == "scene-plan":
        ident(d["location_id"], "location_id")
        seconds(d["story_time"], "story_time")
        cast = set(ids(d["cast"], "cast"))
        ids(d["beats"], "beats")
        ids(d["asset_refs"], "asset_refs")
        dur = seconds(d["estimated_seconds"], "estimated_seconds")
        if dur <= 0:
            S.fail("estimated_seconds", "must be positive")
        for r in records(d["dialogue"], "dialogue", "speaker text"):
            if ident(r["speaker"], "speaker") not in cast:
                S.fail("speaker", "not in scene cast")
            text(r["text"], "dialogue.text", 2000)
        for r in records(d["actions"], "actions", "subject action time_seconds"):
            if ident(r["subject"], "subject") not in cast:
                S.fail("subject", "not in scene cast")
            ident(r["action"], "action")
            if span(r["time_seconds"], "action time")[1] > dur:
                S.fail("action time", "exceeds scene")
        shots(d["shots"], "shots", dur)
        for shot in d["shots"]:
            if not set(shot["subjects"]) <= cast:
                S.fail("shots.subjects", "not in scene cast")
        for k in ("entering_state", "exiting_state"):
            S.obj(d[k], k)
    elif kind == "cast":
        for r in records(d["characters"], "characters", "ace_id ace_version ace_sha256 voice language speed wardrobe"):
            ident(r["ace_id"], "ace_id")
            text(r["ace_version"], "ace_version", 128)
            digest(r["ace_sha256"], "ace_sha256")
            if r["voice"] is not None:
                ident(r["voice"], "voice")
                text(r["language"], "language", 32)
                S.number(r["speed"], "speed", lo=0.25, hi=4)
            elif r["language"] is not None or r["speed"] is not None:
                S.fail("voice", "silent cast requires null language and speed")
            S.obj(r["wardrobe"], "wardrobe")
    elif kind == "shot-plan":
        ident(d["scene_id"], "scene_id")
        shots(d["shots"], "shots")
    elif kind == "screenplay":
        S.obj(d["document"], "document")
        text(d["compiler_version"], "compiler_version", 128)
        # Structural A parser, no file reads from untrusted library references. Custom
        # resolved libraries and assets are a separate C5/C8 semantic gate.
        validate_screenplay(d["document"])
    elif kind == "approval":
        digest(d["artifact_sha256"], "artifact_sha256")
        for key in ("policy_version", "reason", "reviewer", "timestamp"):
            text(d[key], key)
        if d["status"] not in ("accepted", "rejected"):
            S.fail("status", "invalid approval status")
    elif kind == "run":
        digest(d["revision_sha256"], "revision_sha256")
        for k in ("stages", "provider", "usage", "dependencies", "outputs", "verification"):
            S.obj(d[k], k)
        if type(d["status"]) is not str or d["status"] not in set(STATES) | TERMINAL:
            S.fail("status", "unknown run state")


@dataclass(frozen=True)
class Artifact:
    project_id: str
    kind: str
    artifact_id: str
    revision: int
    raw: bytes
    sha256: str

    @classmethod
    def parse(cls, value):
        raw = canonical(value)
        keys = {"schema_version", "project_id", "kind", "id", "revision", "data", "extensions"}
        S.obj(value, "artifact", allowed=keys, required=keys - {"extensions"})
        if type(value["schema_version"]) is not int or value["schema_version"] != VERSION:
            S.fail("schema_version", "unsupported; explicit migration required")
        p = ident(value["project_id"], "project_id")
        k = value["kind"]
        if not isinstance(k, str) or k not in FIELDS:
            S.fail("kind", "unknown artifact kind")
        aid = ident(value["id"], "id")
        r = S.integer(value["revision"], "revision", lo=1, hi=2**31 - 1)
        ext = S.obj(value.get("extensions", {}), "extensions")
        for namespace, item in ext.items():
            ident(namespace, "extension namespace")
            S.obj(item, "extension namespace value")
        validate_data(k, value["data"])
        return cls(p, k, aid, r, raw, sha(raw))


def transition(current, target):
    if type(current) is not str or type(target) is not str or current not in STATES or current == "COMPLETE":
        S.fail("state", "terminal state requires a new run")
    next_state = STATES[STATES.index(current) + 1]
    if target != next_state and target not in {"BLOCKED", "FAILED", "CANCELLED"}:
        S.fail("state", "illegal transition")
    return target
