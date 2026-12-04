"""Digest-pinned ACE definitions at the screenplay boundary.

The engine compiler validates complete rig/capability semantics before building.
Studio independently binds the immutable envelope and digest here, including when
re-reading a published generation without the character-engine checkout.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from . import schema as S

PIN_KEYS = {"kind", "characterId", "revision", "digest", "definition"}
PIN_ID = re.compile(r"ace_[a-z0-9_]{1,60}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def definition_digest(definition: dict, where: str) -> str:
    # Reject lossy Python -> ECMAScript numbers and non-JSON objects before the
    # Node helper. It uses ECMAScript number spelling, as ACE's pin format does.
    count = 0

    def check(value, depth=0):
        nonlocal count
        count += 1
        if depth > 32 or count > 20000:
            S.fail(where, "definition too complex")
        if value is None or type(value) in (str, bool):
            return
        if type(value) in (int, float):
            if (type(value) is int and abs(value) > 2**53 - 1) or not math.isfinite(value):
                S.fail(where, "requires finite, lossless JSON numbers")
            return
        if type(value) is list:
            for item in value:
                check(item, depth + 1)
            return
        if type(value) is dict and all(type(k) is str for k in value):
            for key, item in value.items():
                check(key, depth + 1)
                check(item, depth + 1)
            return
        S.fail(where, "definition must contain JSON data only")

    check(definition)
    try:
        payload = json.dumps(definition, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(payload) > 2000000:
            S.fail(where, "definition exceeds 2 MB")
        node = shutil.which("node")
        if not node:
            S.fail(where, "Node is required for Foundry pin validation")
        result = subprocess.run([node, str(Path(__file__).with_name("foundry_pin.mjs"))], input=payload,
                                capture_output=True, timeout=10)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        S.fail(where, f"cannot validate Foundry digest: {exc}")
    digest = result.stdout.decode("ascii", errors="replace").strip()
    if result.returncode or not SHA256.fullmatch(digest):
        S.fail(where, "invalid Foundry data: " + result.stderr.decode("utf-8", errors="replace").strip()[:200])
    return digest


def validate_pin(value, where: str) -> dict:
    pin = S.obj(value, where, allowed=PIN_KEYS, required=PIN_KEYS)
    kind = S.string(pin["kind"], f"{where}.kind")
    if kind not in ("core", "species", "visual", "mechanical"):
        S.fail(f"{where}.kind", "must be core, species, visual or mechanical")
    cid = S.string(pin["characterId"], f"{where}.characterId", min_len=5, max_len=64)
    if not PIN_ID.fullmatch(cid):
        S.fail(f"{where}.characterId", "must be an ACE identity")
    revision = S.integer(pin["revision"], f"{where}.revision", lo=1, hi=2**31 - 1)
    digest = S.string(pin["digest"], f"{where}.digest", min_len=64, max_len=64)
    if not SHA256.fullmatch(digest):
        S.fail(f"{where}.digest", "must be lowercase SHA-256")
    definition = S.obj(pin["definition"], f"{where}.definition")
    if kind == "visual":
        vp = f"{where}.definition"
        S.obj(definition, vp, allowed={"family", "base", "selection"}, required={"family", "base", "selection"})
        if definition["family"] != "human":
            S.fail(f"{vp}.family", "visual definitions require a human")
        selection = S.obj(definition["selection"], f"{vp}.selection",
                          allowed={"schemaVersion", "hair", "clothing", "face", "expression", "accessories"},
                          required={"schemaVersion", "hair", "clothing", "face", "expression", "accessories"})
        if S.integer(selection["schemaVersion"], f"{vp}.selection.schemaVersion") != 1:
            S.fail(f"{vp}.selection.schemaVersion", "must be 1")

        def asset_ref(value, path, nullable=True):
            if value is None and nullable:
                return
            S.obj(value, path, allowed={"id", "digest"}, required={"id", "digest"})
            name = S.string(value["id"], f"{path}.id", min_len=1, max_len=64)
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                S.fail(f"{path}.id", "must be a local catalog ID")
            sha = S.string(value["digest"], f"{path}.digest", min_len=64, max_len=64)
            if not SHA256.fullmatch(sha):
                S.fail(f"{path}.digest", "must be lowercase SHA-256")

        for key in ("hair", "clothing", "face", "expression"):
            asset_ref(selection[key], f"{vp}.selection.{key}")
        for index, value in enumerate(S.arr(selection["accessories"], f"{vp}.selection.accessories", max_len=4)):
            asset_ref(value, f"{vp}.selection.accessories[{index}]", nullable=False)
    base = S.obj(definition.get("base"), f"{where}.definition.base") if kind == "visual" else definition
    identity_key = "id" if kind in ("species", "mechanical") else "characterId"
    defined_revision = 1 if kind == "mechanical" else base.get("revision")
    if base.get(identity_key) != cid or type(defined_revision) is not int or defined_revision != revision:
        S.fail(where, "pin identity/revision differs from its definition")
    if definition_digest(definition, f"{where}.definition") != digest:
        S.fail(f"{where}.digest", "does not match the definition")
    return pin


def identity(entry: dict) -> str:
    return entry["foundry"]["characterId"] if "foundry" in entry else entry.get("rig") or entry.get("species") or "narrator"


def pin_record(pin: dict) -> dict:
    return {key: pin[key] for key in ("kind", "characterId", "revision", "digest")}


def human(pin: dict) -> bool:
    return pin["kind"] != "species" and pin["definition"].get("family") == "human"


def costume_pin(original: dict, value, where: str) -> dict:
    proposed = validate_pin(value, where)
    if original["kind"] not in ("core", "visual") or proposed["kind"] not in ("core", "visual"):
        S.fail(where, "costumes require a core or visual character")
    if proposed["characterId"] != original["characterId"]:
        S.fail(where, "costume cannot change the character identity")

    def base(pin):
        return pin["definition"]["base"] if pin["kind"] == "visual" else pin["definition"]

    def immutable(pin):
        # The editor publishes wardrobe edits as new revisions. Only revision,
        # wardrobe and its derived asset list may differ; morphology/voice/
        # seed/capabilities/identity fingerprint must remain identical.
        return {k: v for k, v in base(pin).items() if k not in ("wardrobe", "assets", "revision")}

    if immutable(original) != immutable(proposed):
        S.fail(where, "costume cannot change morphology, voice, capabilities or identity metadata")
    for key in ("hair", "face", "expression"):
        before = original["definition"]["selection"].get(key) if original["kind"] == "visual" else None
        after = proposed["definition"]["selection"].get(key) if proposed["kind"] == "visual" else None
        if before != after:
            S.fail(where, f"costume cannot change the pinned {key}")
    return proposed


def validate_environment(value, where: str) -> dict:
    keys = {"schemaVersion", "id", "assetDigest", "aspect", "lighting"}
    env = S.obj(value, where, allowed=keys, required=keys)
    if S.integer(env["schemaVersion"], f"{where}.schemaVersion") != 1:
        S.fail(f"{where}.schemaVersion", "must be 1")
    name = S.string(env["id"], f"{where}.id", min_len=1, max_len=64)
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        S.fail(f"{where}.id", "must be a catalog ID")
    digest = S.string(env["assetDigest"], f"{where}.assetDigest", min_len=64, max_len=64)
    if not SHA256.fullmatch(digest):
        S.fail(f"{where}.assetDigest", "must be lowercase SHA-256")
    if env["aspect"] not in ("16:9", "9:16"):
        S.fail(f"{where}.aspect", "must be 16:9 or 9:16")
    if env["lighting"] not in ("day", "evening", "night"):
        S.fail(f"{where}.lighting", "must be day, evening or night")
    return env


def validate_mechanical_steps(value, where: str) -> list:
    steps = S.arr(value, where, min_len=1, max_len=32)
    end = 0.0
    for i, step in enumerate(steps):
        p = f"{where}[{i}]"
        S.obj(step, p, allowed={"start", "duration", "action"}, required={"start", "duration", "action"})
        start = S.number(step["start"], f"{p}.start", lo=0, hi=120)
        duration = S.number(step["duration"], f"{p}.duration", lo=.5, hi=8)
        if any(abs(t * 1000 - round(t * 1000)) > 1e-7 for t in (start, duration)):
            S.fail(p, "mechanical timing must align to milliseconds")
        if start < end - 1e-9 or start + duration > 120:
            S.fail(p, "mechanical steps must not overlap or exceed 120 seconds")
        end = start + duration
        action = S.arr(step["action"], f"{p}.action", min_len=1, max_len=2)
        name, args = action[0], action[1:]
        if name == "signal":
            if args:
                S.fail(f"{p}.action", "signal takes no arguments")
        elif name == "walk":
            if len(args) != 1 or abs(S.number(args[0], f"{p}.action[1]", lo=-100, hi=100)) < 4:
                S.fail(f"{p}.action", "walk requires a signed distance of 4 to 100 rig units")
        elif name == "idle":
            if len(args) != 1 or S.number(args[0], f"{p}.action[1]", lo=.5, hi=8) != duration:
                S.fail(f"{p}.action", "idle argument must equal its duration")
        elif name in ("turn", "mood"):
            allowed = ("left", "right") if name == "turn" else ("alert", "happy", "curious", "sleepy")
            if len(args) != 1 or args[0] not in allowed:
                S.fail(f"{p}.action", f"{name} requires one of {allowed}")
        elif name == "reach":
            if len(args) != 1:
                S.fail(f"{p}.action", "reach requires a local target point")
            target = S.obj(args[0], f"{p}.action[1]", allowed={"x", "y"}, required={"x", "y"})
            S.number(target["x"], f"{p}.action[1].x", lo=0, hi=400)
            S.number(target["y"], f"{p}.action[1].y", lo=0, hi=292)
        else:
            S.fail(f"{p}.action", "unknown mechanical action")
    return steps


def validate_camera_track(value, where: str, mechanical: list[dict]) -> list:
    """Admit only the pinned B119 world camera data contract, never transforms.

    The native compiler independently verifies each preset digest and samples
    its camera bounds. This ingress check does not claim rendered framing.
    """
    names = {actor["name"] for actor in mechanical if actor.get("steps")}
    presets = {"lateral_reveal", "arc_reveal", "dolly_in", "dolly_out",
               "tilt_down", "tilt_up", "parallax_dolly", "dialogue_reframe",
               "inspection_path", "follow_mark"}
    rows = S.arr(value, where, max_len=32)
    end = 0
    for i, row in enumerate(rows):
        path = f"{where}[{i}]"
        S.obj(row, path, required={"start", "duration", "preset"})
        pin = S.obj(row["preset"], f"{path}.preset", allowed={"id", "digest"}, required={"id", "digest"})
        name = S.string(pin["id"], f"{path}.preset.id")
        if name not in presets:
            S.fail(f"{path}.preset.id", "requires an admitted native world camera preset")
        value_digest = S.string(pin["digest"], f"{path}.preset.digest", min_len=64, max_len=64)
        if not SHA256.fullmatch(value_digest):
            S.fail(f"{path}.preset.digest", "must be lowercase SHA-256; native compiler verifies the registry pin")
        keys = {"start", "duration", "preset"} | ({"target"} if name == "follow_mark" else set())
        S.obj(row, path, allowed=keys, required=keys)
        if name == "follow_mark":
            target = S.string(row["target"], f"{path}.target")
            if target not in names:
                S.fail(f"{path}.target", "follow_mark requires a named mechanical sequence")
        start = S.number(row["start"], f"{path}.start", lo=0, hi=120)
        duration = S.number(row["duration"], f"{path}.duration", lo=.15, hi=40)
        if any(abs(t * 1000 - round(t * 1000)) > 1e-7 for t in (start, duration)):
            S.fail(path, "camera timing must align to milliseconds")
        start_ms, duration_ms = round(start * 1000), round(duration * 1000)
        if start_ms < end or start_ms + duration_ms > 120000:
            S.fail(path, "camera entries must not overlap or exceed 120 seconds")
        end = start_ms + duration_ms
    return rows
