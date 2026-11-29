"""Strict JSON ingress: no duplicate keys, no NaN/Infinity, no silent type coercion, field paths in errors.

Every accessor takes a `path` (e.g. "scenes[1].script[3].say") and raises AetherError naming it.
Booleans are never accepted as numbers and strings are never accepted as numbers or booleans.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .config import AetherError

MAX_TEXT = 2000          # characters in one spoken line / caption
MAX_LABEL = 200          # titles, descriptions, names


class SchemaError(AetherError):
    pass


def fail(path: str, msg: str):
    raise SchemaError(f"{path or '<root>'}: {msg}")


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise SchemaError(f"duplicate JSON key {k!r}")
        out[k] = v
    return out


def _no_constant(name):
    raise SchemaError(f"non-finite number {name} is not valid JSON here")


def loads(text: str, what: str = "JSON"):
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except SchemaError as exc:
        raise SchemaError(f"{what}: {exc}") from None
    except ValueError as exc:
        raise SchemaError(f"{what}: invalid JSON: {exc}") from None


def load_file(path: Path, what: str | None = None):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SchemaError(f"{what or path}: not UTF-8 text") from None
    return loads(text, what or Path(path).name)


def typename(v) -> str:
    return {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", dict: "object", type(None): "null"}.get(type(v), type(v).__name__)


def obj(v, path: str, *, allowed: set | None = None, required: set = frozenset()) -> dict:
    if not isinstance(v, dict):
        fail(path, f"must be an object, got {typename(v)}")
    if allowed is not None:
        extra = sorted(set(v) - set(allowed))
        if extra:
            fail(path, f"unknown key(s) {extra}; allowed: {sorted(allowed)}")
    missing = sorted(set(required) - set(v))
    if missing:
        fail(path, f"missing required key(s) {missing}")
    return v


def arr(v, path: str, *, min_len: int = 0, max_len: int | None = None) -> list:
    if not isinstance(v, list):
        fail(path, f"must be an array, got {typename(v)}")
    if len(v) < min_len:
        fail(path, f"needs at least {min_len} item(s)")
    if max_len is not None and len(v) > max_len:
        fail(path, f"at most {max_len} item(s)")
    return v


def string(v, path: str, *, min_len: int = 0, max_len: int = MAX_LABEL, strip: bool = False) -> str:
    if not isinstance(v, str):
        fail(path, f"must be a string, got {typename(v)}")
    s = v.strip() if strip else v
    if len(s) < min_len:
        fail(path, "must not be empty" if min_len == 1 else f"needs at least {min_len} characters")
    if len(s) > max_len:
        fail(path, f"at most {max_len} characters (got {len(s)})")
    return s


def boolean(v, path: str) -> bool:
    if not isinstance(v, bool):
        fail(path, f"must be true or false, got {typename(v)}")
    return v


def integer(v, path: str, *, lo: int | None = None, hi: int | None = None) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        fail(path, f"must be an integer, got {typename(v)}")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        fail(path, f"{v} outside {lo}..{hi}")
    return v


def number(v, path: str, *, lo: float | None = None, hi: float | None = None, lo_open: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        fail(path, f"must be a number, got {typename(v)}")
    if not math.isfinite(v):
        fail(path, "must be finite")
    if lo is not None and (v <= lo if lo_open else v < lo):
        fail(path, f"{v} must be {'>' if lo_open else '>='} {lo}")
    if hi is not None and v > hi:
        fail(path, f"{v} must be <= {hi}")
    return float(v)


def get(d: dict, key: str, path: str, check, default=None, **kw):
    """d[key] validated by check(...) or `default` when absent. Explicit null is an error."""
    if key not in d:
        return default
    return check(d[key], f"{path}.{key}" if path else key, **kw)
