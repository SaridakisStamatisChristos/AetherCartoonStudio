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


def human(pin: dict) -> bool:
    return pin["kind"] != "species" and pin["definition"].get("family") == "human"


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
