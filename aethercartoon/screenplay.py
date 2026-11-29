"""Screenplay JSON -> validated film plan -> one character-skill-build scene.json per scene.

Screenplay (see docs/SCREENPLAY.md):

  {
    "title": "A Day Out", "id": "a-day-out",
    "output":  { "width": 1920, "height": 1080, "fps": 30, "quality": "looks" },
    "canvas":  { "width": 1920, "height": 1080 },
    "transition": { "kind": "fade", "duration": 0.8 },
    "subtitles": true, "poster": 2.0,
    "intro": { "title": "A Day Out", "text": "..." }, "outro": { ... },
    "scenes": [
      { "id": "cafe", "background": {...}, "props": [...], "camera": true, "captions": true,
        "characters": [ { "name": "mia", "x": 640, "enter": "left", "faces": "rosa" } ],
        "script": [ { "who": "rosa", "say": "Good morning!", "do": ["wave"] }, ... ] }
    ]
  }

Characters are referenced by library name; rig, height, species and voice come from the library
(continuity). "voice" is never passed to the upstream compiler (its adapter is Vietnamese TTS);
every spoken line gets a Kokoro WAV instead.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import AetherError, Settings
from .util import read_json

FILM_KEYS = {"title", "id", "output", "canvas", "transition", "subtitles", "poster", "intro", "outro", "scenes", "library", "seed", "_about", "description"}
OUTPUT_KEYS = {"width", "height", "fps", "quality"}
QUALITIES = ("draft", "looks", "standard", "high", "delivery")
TRANSITIONS = {"fade": "fade", "cut": None, "slide": "slideleft", "wipe": "wipeleft", "dissolve": "dissolve", "fadeblack": "fadeblack"}
# Scene keys passed through to tools/scene.py (its TOP_KEYS minus what the engine manages).
SCENE_PASSTHROUGH = {"seed", "gap", "background", "props", "camera", "captions", "layout", "music", "musicVolume", "set", "sides", "marks", "sounds", "hook"}
SCENE_KEYS = SCENE_PASSTHROUGH | {"id", "characters", "script", "title"}
# Per-scene placement keys a screenplay may set on a library character (upstream CHARACTER_KEYS minus identity).
PLACEMENT_KEYS = {"name", "x", "enter", "seated", "faces", "holds", "holdsHidden", "z", "on", "wears", "side", "rides", "inTub"}
IDENTITY_KEYS = {"id", "rig", "species", "height", "voice"}
LIBRARY_KEYS = {"rig", "species", "height", "voice", "speed", "lang", "narrator", "description", "wears"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


@dataclass
class Line:
    scene: str
    who: str
    text: str
    voice: str
    speed: float
    lang: str
    turn: dict  # the upstream turn dict that receives "audio"


@dataclass
class ScenePlan:
    id: str
    index: int
    upstream: dict              # scene.json for tools/scene.py, "audio" filled in later
    lines: list[Line] = field(default_factory=list)
    cast: dict = field(default_factory=dict)   # name -> {rig, voice}


@dataclass
class FilmPlan:
    id: str
    title: str
    width: int
    height: int
    canvas: tuple[int, int]
    fps: int
    quality: str
    transition: str | None
    transition_duration: float
    subtitles: bool
    poster: float | None
    scenes: list[ScenePlan]
    library: dict
    source: Path | None = None


def load_library(settings: Settings, path: str | Path | None = None) -> dict:
    p = Path(path) if path else settings.library_dir / "characters.json"
    if not p.is_file():
        raise AetherError(f"character library not found: {p}")
    chars = read_json(p).get("characters", {})
    for name, c in chars.items():
        unknown = set(c) - LIBRARY_KEYS
        if unknown:
            raise AetherError(f"library {p.name}: character {name!r} has unknown keys {sorted(unknown)}")
        if not c.get("narrator") and not (c.get("rig") or c.get("species")):
            raise AetherError(f"library: character {name!r} needs a 'rig' or a 'species'")
    return chars


def _err(where: str, msg: str):
    raise AetherError(f"screenplay {where}: {msg}")


def _turns(script):
    for entry in script:
        if isinstance(entry, dict) and "together" in entry:
            yield from _turns(entry["together"])
        elif isinstance(entry, dict):
            yield entry


def parse(data: dict, settings: Settings, *, source: Path | None = None, overrides: dict | None = None) -> FilmPlan:
    overrides = overrides or {}
    unknown = set(data) - FILM_KEYS
    if unknown:
        _err("", f"unknown keys {sorted(unknown)}")
    film_id = data.get("id") or (source.stem.replace(".screenplay", "") if source else "film")
    film_id = re.sub(r"[^a-z0-9-]+", "-", film_id.lower()).strip("-")
    if not ID_RE.match(film_id):
        _err("id", f"{film_id!r} must be lowercase letters, digits and '-'")
    lib_path = data.get("library")
    if lib_path and source:
        lib_path = (source.parent / lib_path).resolve()
    library = load_library(settings, lib_path)

    out = dict(data.get("output", {}))
    if set(out) - OUTPUT_KEYS:
        _err("output", f"unknown keys {sorted(set(out) - OUTPUT_KEYS)}")
    out.update({k: v for k, v in overrides.items() if v is not None and k in OUTPUT_KEYS})
    width, height, fps = int(out.get("width", 1920)), int(out.get("height", 1080)), int(out.get("fps", 30))
    quality = out.get("quality", "looks")
    if not (128 <= width <= 7680 and 128 <= height <= 4320) or width % 2 or height % 2:
        _err("output", f"resolution {width}x{height} must be even and between 128x128 and 7680x4320")
    if not (1 <= fps <= 120):
        _err("output", f"fps {fps} outside 1..120")
    if quality not in QUALITIES:
        _err("output", f"quality must be one of {QUALITIES}")
    canvas = data.get("canvas", {})
    cw, ch = int(canvas.get("width", 1920)), int(canvas.get("height", 1080))
    if abs(cw / ch - width / height) > 0.01:
        _err("output", f"output {width}x{height} must keep the canvas aspect ratio {cw}x{ch}")

    tr = data.get("transition", {"kind": "fade", "duration": 0.8})
    kind = tr.get("kind", "fade")
    if kind not in TRANSITIONS:
        _err("transition", f"kind must be one of {sorted(TRANSITIONS)}")
    tdur = 0.0 if TRANSITIONS[kind] is None else float(tr.get("duration", 0.8))
    if not (0 <= tdur <= 3):
        _err("transition", "duration must be 0..3 s")

    scenes_src = data.get("scenes")
    if not isinstance(scenes_src, list) or not scenes_src:
        _err("scenes", "needs at least one scene")
    seen_ids, plans = set(), []
    for index, sc in enumerate(scenes_src):
        plans.append(_scene(sc, index, len(scenes_src), library, data, (cw, ch), seen_ids))

    poster = data.get("poster", 1.0)
    return FilmPlan(
        id=film_id, title=data.get("title", film_id), width=width, height=height, canvas=(cw, ch), fps=fps,
        quality=quality, transition=TRANSITIONS[kind], transition_duration=tdur,
        subtitles=bool(data.get("subtitles", True)), poster=None if poster is False else float(poster),
        scenes=plans, library=library, source=source,
    )


def _scene(sc: dict, index: int, count: int, library: dict, film: dict, canvas, seen_ids) -> ScenePlan:
    where = f"scenes[{index}]"
    if not isinstance(sc, dict):
        _err(where, "must be an object")
    unknown = set(sc) - SCENE_KEYS
    if unknown:
        _err(where, f"unknown keys {sorted(unknown)} (allowed: {sorted(SCENE_KEYS)})")
    sid = sc.get("id") or f"scene{index + 1}"
    if not ID_RE.match(sid) or sid in seen_ids:
        _err(where, f"id {sid!r} must be unique, lowercase letters, digits and '-'")
    seen_ids.add(sid)
    where = f"scene {sid!r}"

    up = {k: copy.deepcopy(v) for k, v in sc.items() if k in SCENE_PASSTHROUGH}
    up["id"] = sid
    up["width"], up["height"] = canvas
    if "seed" not in up and "seed" in film:
        up["seed"] = int(film["seed"]) + index
    if index == 0 and film.get("intro"):
        up["intro"] = copy.deepcopy(film["intro"])
    if index == count - 1 and film.get("outro"):
        up["outro"] = copy.deepcopy(film["outro"])

    cast, chars = {}, []
    for n, placement in enumerate(sc.get("characters") or []):
        if isinstance(placement, str):
            placement = {"name": placement}
        name = placement.get("name")
        if name not in library:
            _err(where, f"characters[{n}]: {name!r} is not in the character library ({', '.join(sorted(library))})")
        bad = set(placement) & IDENTITY_KEYS
        if bad:
            _err(where, f"characters[{n}] ({name}): {sorted(bad)} come from the library (continuity); change library/characters.json instead")
        unknown = set(placement) - PLACEMENT_KEYS
        if unknown:
            _err(where, f"characters[{n}] ({name}): unknown keys {sorted(unknown)}")
        if name in cast:
            _err(where, f"character {name!r} listed twice")
        lib = library[name]
        entry = {"name": name}
        if lib.get("narrator"):
            entry["narrator"] = True
        else:
            if lib.get("rig"):
                entry["id"] = lib["rig"]
            if lib.get("species"):
                entry["species"] = lib["species"]
            entry["height"] = lib["height"]
            if lib.get("wears") and "wears" not in placement:
                entry["wears"] = lib["wears"]
            entry.update({k: copy.deepcopy(v) for k, v in placement.items() if k != "name"})
        chars.append(entry)
        cast[name] = {"rig": lib.get("rig") or lib.get("species") or "narrator", "voice": lib.get("voice")}
    if not chars:
        _err(where, "needs at least one character")
    up["characters"] = chars

    script = copy.deepcopy(sc.get("script"))
    if not isinstance(script, list) or not script:
        _err(where, "needs a non-empty script")
    lines = []
    for n, turn in enumerate(_turns(script)):
        who = turn.get("who")
        if who not in cast:
            _err(where, f"script turn {n}: 'who' = {who!r} is not in this scene's characters")
        if "voice" in turn:
            _err(where, f"script turn {n}: 'voice' is set by the library, not per line")
        if "say" in turn and "audio" not in turn:
            lib = library[who]
            if not lib.get("voice"):
                _err(where, f"script turn {n}: {who!r} speaks but has no voice in the library")
            if not str(turn["say"]).strip():
                _err(where, f"script turn {n}: empty 'say'")
            lines.append(Line(sid, who, str(turn["say"]).strip(), lib["voice"], float(lib.get("speed", 1.0)), lib.get("lang", "en-us"), turn))
    up["script"] = script
    return ScenePlan(sid, index, up, lines, cast)


def load(path: str | Path, settings: Settings, overrides: dict | None = None) -> FilmPlan:
    p = Path(path).resolve()
    if not p.is_file():
        raise AetherError(f"screenplay not found: {p}")
    try:
        data = read_json(p)
    except ValueError as exc:
        raise AetherError(f"screenplay {p.name}: invalid JSON: {exc}") from exc
    return parse(data, settings, source=p, overrides=overrides)
