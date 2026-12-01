"""Screenplay asset references (A2 / AC-02, AC-12): resolve, confine, snapshot, fingerprint.

The upstream compiler resolves file references relative to the scene.json it is given. The engine writes
that scene.json into its own build folder, so every reference is resolved HERE against the screenplay's
folder (or an explicitly allowed root), copied by value into the build folder under a content-addressed
name, and rewritten. The compile cache key therefore includes the referenced bytes, and the bytes that
were hashed are exactly the bytes the compiler reads (no time-of-check/time-of-use gap).

Supported (images): background.image, props[].image, props[].items[].image, set.cutouts[].image|screen,
set.panels[].image, turn show.image, intro/outro logo.
Supported (sounds, A8): scene sounds[<key>].file (WAV only; verified as a stem: verify.py "sfx" check).
Rejected until verifiable (A4): music, turn audio (explicit audio files).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from .config import AetherError

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
SOUND_EXT = {".wav"}
MAX_SOUND_S = 30.0
MAX_ASSET_BYTES = 64 * 1024 * 1024
WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$", re.I)


@dataclass
class Asset:
    field: str          # e.g. scenes[0].background.image
    source: str         # as written in the screenplay
    sha256: str
    size: int
    name: str           # assets/<sha16>-<safe name> inside the build src folder
    data: bytes
    fields: list = None # every field that references this file (A8: two sound keys may share one file)

    def __post_init__(self):
        if self.fields is None:
            self.fields = [self.field]


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)[:64].strip("._") or "asset"
    return stem


def resolve(ref, field: str, base: Path, roots: list[Path], kinds: set = IMAGE_EXT) -> Path:
    if not isinstance(ref, str) or not ref.strip():
        raise AetherError(f"{field}: must be a non-empty file path")
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", ref) or ref.startswith(("data:", "//")):
        raise AetherError(f"{field}: {ref!r} is a URL; only local files inside the allowed asset roots are supported")
    parts = re.split(r"[\\/]", ref)
    for part in parts:
        if WIN_RESERVED.match(part):
            raise AetherError(f"{field}: {ref!r} uses a reserved device name ({part})")
    raw = Path(ref)
    candidate = raw if raw.is_absolute() else base / raw
    try:
        real = candidate.resolve(strict=True)          # follows symlinks and junctions
    except (FileNotFoundError, OSError):
        raise AetherError(f"{field}: file not found: {ref} (looked in {base})") from None
    real_roots = [r.resolve() for r in roots]
    if not any(real == r or r in real.parents for r in real_roots):
        raise AetherError(f"{field}: {ref!r} resolves outside the allowed asset roots ({', '.join(map(str, real_roots))}); "
                          "add a trusted folder with --asset-root")
    if not real.is_file():
        raise AetherError(f"{field}: {ref!r} is not a regular file")
    if real.suffix.lower() not in kinds:
        what = "sounds" if kinds is SOUND_EXT else "images"
        raise AetherError(f"{field}: {ref!r} has unsupported type {real.suffix!r}; {what}: {sorted(kinds)}")
    return real


def _sound_refs(scene: dict, sidx: int):
    """A8: (container, key, field_path) for every scene sound file (screenplay.py normalised entries to dicts)."""
    for key, spec in (scene.get("sounds") or {}).items():
        if isinstance(spec, dict) and "file" in spec:
            yield spec, "file", f"scenes[{sidx}].sounds.{key}.file"


def _check_sound(data: bytes, field: str) -> None:
    import io

    import soundfile as sf
    try:
        info = sf.info(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - any decoder error is a bad input file
        raise AetherError(f"{field}: not a readable WAV file ({exc})") from None
    if info.format != "WAV" or not info.frames or info.samplerate < 8000 or info.channels not in (1, 2):
        raise AetherError(f"{field}: must be a mono or stereo WAV of at least 8 kHz with audio (got {info.format}, {info.channels} ch, {info.samplerate} Hz, {info.frames} frames)")
    if info.frames / info.samplerate > MAX_SOUND_S:
        raise AetherError(f"{field}: {info.frames / info.samplerate:.1f} s is longer than the {MAX_SOUND_S:g} s limit for a sound effect")


def _image_refs(scene: dict, sidx: int):
    """Yield (container, key, field_path) for every supported image reference in one upstream scene."""
    p = f"scenes[{sidx}]"
    bg = scene.get("background")
    if isinstance(bg, dict) and "image" in bg:
        yield bg, "image", f"{p}.background.image"
    for i, prop in enumerate(scene.get("props") or []):
        if isinstance(prop, dict):
            if "image" in prop:
                yield prop, "image", f"{p}.props[{i}].image"
            for j, item in enumerate(prop.get("items") or [] if isinstance(prop.get("items"), list) else []):
                if isinstance(item, dict) and "image" in item:
                    yield item, "image", f"{p}.props[{i}].items[{j}].image"
    st = scene.get("set")
    if isinstance(st, dict):
        for coll in ("cutouts", "panels"):
            for i, item in enumerate(st.get(coll) or [] if isinstance(st.get(coll), list) else []):
                if isinstance(item, dict):
                    for key in ("image", "screen"):
                        if key in item and isinstance(item[key], str):
                            yield item, key, f"{p}.set.{coll}[{i}].{key}"
    for card in ("intro", "outro"):
        c = scene.get(card)
        if isinstance(c, dict) and "logo" in c:
            yield c, "logo", f"{card}.logo"
    for n, entry in enumerate(scene.get("script") or []):
        turns = entry.get("together", []) if isinstance(entry, dict) and "together" in entry else [entry]
        for t in turns:
            show = t.get("show") if isinstance(t, dict) else None
            if isinstance(show, dict) and "image" in show:
                yield show, "image", f"{p}.script[{n}].show.image"


def snapshot(scene: dict, sidx: int, base: Path, roots: list[Path]) -> list[Asset]:
    """Rewrite every image and sound reference in `scene` (in place) to assets/<sha16>-<name>; return the snapshots.
    A file referenced twice (e.g. one sound for two actions) is one snapshot; its first field names it."""
    out, by_path = [], {}
    refs = [(c, k, f, IMAGE_EXT) for c, k, f in _image_refs(scene, sidx)] + [(c, k, f, SOUND_EXT) for c, k, f in _sound_refs(scene, sidx)]
    for container, key, field, kinds in refs:
        real = resolve(container[key], field, base, roots, kinds)
        if real not in by_path:
            data = real.read_bytes()
            if len(data) > MAX_ASSET_BYTES:
                raise AetherError(f"{field}: {len(data)} bytes exceeds the {MAX_ASSET_BYTES} byte limit")
            if kinds is SOUND_EXT:
                _check_sound(data, field)
            digest = hashlib.sha256(data).hexdigest()
            by_path[real] = Asset(field, container[key], digest, len(data), f"assets/{digest[:16]}-{_safe_name(real.name)}", data)
            out.append(by_path[real])
        elif field not in by_path[real].fields:
            by_path[real].fields.append(field)
        container[key] = by_path[real].name
    return out


def write(assets: list[Asset], src_dir: Path) -> None:
    for a in assets:
        dst = src_dir / a.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(a.data)
