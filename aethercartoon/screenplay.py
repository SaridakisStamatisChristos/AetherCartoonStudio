"""Screenplay JSON -> strictly validated film plan -> one character-skill-build scene.json per scene.

Format reference: docs/SCREENPLAY.md. Validation is strict (A1 / AC-12): no duplicate JSON keys, no
NaN/Infinity, no bool<->number or string<->number/bool coercion, every error names its field path.

Characters are referenced by library name; rig, height, species and voice come from the library
(continuity). "voice" is never passed to the upstream compiler (its adapter is Vietnamese TTS);
every spoken line gets a Kokoro WAV instead.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import schema as S
from . import foundry
from .config import AetherError, Settings

FILM_KEYS = {"title", "id", "output", "canvas", "transition", "subtitles", "poster", "intro", "outro", "scenes", "library", "seed", "_about", "description"}
OUTPUT_KEYS = {"width", "height", "fps", "quality", "lipsync"}
CANVAS_KEYS = {"width", "height"}
TRANSITION_KEYS = {"kind", "duration"}
CARD_KEYS = {"title", "text", "cta", "logo", "dur", "color"}
QUALITIES = ("draft", "looks", "standard", "high", "delivery")
LIPSYNC_BACKENDS = ("auto", "rhubarb", "spectral", "amplitude")   # = lipsync.BACKENDS (first is the default)
TRANSITIONS = {"fade": "fade", "cut": None, "slide": "slideleft", "wipe": "wipeleft", "dissolve": "dissolve", "fadeblack": "fadeblack"}
# Scene keys passed through to tools/scene.py (its TOP_KEYS minus what the engine manages).
SCENE_PASSTHROUGH = {"seed", "gap", "background", "props", "camera", "captions", "layout", "music", "musicVolume", "set", "sides", "marks", "sounds", "hook", "foundryEnvironment", "cameraTrack"}
SCENE_KEYS = SCENE_PASSTHROUGH | {"id", "characters", "script", "title"}
# Upstream turn keys (character-skill-build tools/scenelib/schema.py TURN_KEYS) plus "together".
TURN_KEYS = {"who", "say", "audio", "dur", "do", "shot", "mood", "show", "voice", "enter", "exit", "view", "phone", "toast", "popup", "mark", "lamp", "power", "sky"}
# Per-scene placement keys a screenplay may set on a library character (upstream CHARACTER_KEYS minus identity).
PLACEMENT_KEYS = {"name", "x", "enter", "seated", "faces", "holds", "holdsHidden", "z", "on", "wears", "side", "rides", "inTub", "mark", "steps", "costume"}
IDENTITY_KEYS = {"id", "rig", "species", "height", "voice", "foundry"}
LIBRARY_KEYS = {"rig", "species", "height", "voice", "speed", "lang", "narrator", "description", "wears", "foundry"}
LANGS = ("en-us", "en-gb")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")        # no '-': speech files are named <who>-<key>.wav
VOICE_RE = re.compile(r"^[a-z]{2}_[a-z0-9]+$")
MAX_SCENES, MAX_TURNS, MAX_CHARS = 200, 500, 24
# A8: per-action sound effects (upstream "sounds"): "action" for any character, "who.action" for one.
SOUND_KEY_RE = re.compile(r"^(?:([a-z][a-z0-9_]{0,31})\.)?([A-Za-z][A-Za-z0-9]{0,63})$")
MAX_SOUNDS = 32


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
    sounds: dict = field(default_factory=dict)  # A8: key -> {"file", "volume", "at"} as declared (file as written)
    appearances: dict = field(default_factory=dict)  # effective immutable Foundry pins, including intentional costumes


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
    overrides: dict = field(default_factory=dict)   # effective CLI overrides (recorded so verification re-derives the same plan)
    lipsync: str = "auto"                           # requested mouth-cue backend (A5, lipsync.py); the selected one is in the manifest


# ---------------------------------------------------------------------------------------------- #
def validate_library(data, where: str) -> dict:
    S.obj(data, where, allowed={"characters", "_about"}, required={"characters"})
    chars = S.obj(data["characters"], f"{where}.characters")
    if not chars:
        S.fail(f"{where}.characters", "is empty")
    for name, c in chars.items():
        p = f"{where}.characters.{name}"
        if not NAME_RE.match(name):
            S.fail(p, "names are lowercase letters, digits and '_' (max 32), starting with a letter")
        S.obj(c, p, allowed=LIBRARY_KEYS)
        narrator = S.get(c, "narrator", p, S.boolean, False)
        if "foundry" in c:
            foundry.validate_pin(c["foundry"], f"{p}.foundry")
            if set(c) & {"rig", "species", "narrator", "wears"}:
                S.fail(p, "Foundry identity and wardrobe must come exclusively from the pinned definition")
            if c["foundry"]["kind"] == "mechanical" and "voice" in c:
                S.fail(f"{p}.voice", "mechanical actors do not speak")
        S.get(c, "rig", p, S.string, min_len=1, max_len=64)
        S.get(c, "species", p, S.string, min_len=1, max_len=64)
        S.get(c, "description", p, S.string, max_len=S.MAX_TEXT)
        S.get(c, "height", p, S.number, lo=0, hi=4000, lo_open=True)
        voice = S.get(c, "voice", p, S.string, min_len=1, max_len=64)
        if voice is not None and not VOICE_RE.match(voice):
            S.fail(f"{p}.voice", f"{voice!r} is not a Kokoro voice id (e.g. af_heart)")
        S.get(c, "speed", p, S.number, lo=0.5, hi=2.0)
        lang = S.get(c, "lang", p, S.string)
        if lang is not None and lang not in LANGS:
            S.fail(f"{p}.lang", f"must be one of {LANGS}")
        if "wears" in c and not isinstance(c["wears"], str):
            for i, w in enumerate(S.arr(c["wears"], f"{p}.wears", min_len=1)):
                S.string(w, f"{p}.wears[{i}]", min_len=1)
        if narrator:
            if not voice:
                S.fail(p, "a narrator needs a voice")
        elif not (c.get("rig") or c.get("species") or c.get("foundry")):
            S.fail(p, "needs a 'rig' or a 'species', or a pinned 'foundry' (or narrator: true)")
        elif "height" not in c:
            S.fail(p, "needs a 'height'")
    return chars


def load_library(settings: Settings, path: str | Path | None = None) -> dict:
    p = Path(path) if path else settings.library_dir / "characters.json"
    if not p.is_file():
        raise AetherError(f"character library not found: {p}")
    return validate_library(S.load_file(p, f"library {p.name}"), f"library {p.name}")


def _turns(script):
    for entry in script:
        if "together" in entry:
            yield from entry["together"]
        else:
            yield entry


def _check_turn(t, p: str, nested: bool) -> None:
    S.obj(t, p)
    if "together" in t:
        if nested:
            S.fail(p, '"together" cannot be nested')
        S.obj(t, p, allowed={"together"})
        for i, sub in enumerate(S.arr(t["together"], f"{p}.together", min_len=1, max_len=MAX_CHARS)):
            _check_turn(sub, f"{p}.together[{i}]", True)
        return
    S.obj(t, p, allowed=TURN_KEYS, required={"who"})
    S.string(t["who"], f"{p}.who", min_len=1, max_len=64)
    if "voice" in t:
        S.fail(f"{p}.voice", "voices are set by the library, not per line")
    if "say" in t:
        S.string(t["say"], f"{p}.say", min_len=1, max_len=S.MAX_TEXT, strip=True)
    if "do" in t:
        S.arr(t["do"], f"{p}.do", max_len=32)
    S.get(t, "dur", p, S.number, lo=0, hi=600, lo_open=True)
    S.get(t, "mood", p, S.string, min_len=1, max_len=64)
    if "audio" in t:
        S.fail(f"{p}.audio", "explicit audio files are not supported (the verifier only models synthesized dialogue); spoken lines are synthesized from 'say'")
    if "shot" in t and t["shot"] is not False and not isinstance(t["shot"], (str, list)):
        S.fail(f"{p}.shot", f"must be false, a string or an array, got {S.typename(t['shot'])}")


def _int_dim(v, path, hi):
    return S.integer(v, path, lo=128, hi=hi)


def parse(data, settings: Settings | None, *, source: Path | None = None, overrides: dict | None = None,
          library: dict | None = None) -> FilmPlan:
    """library: an explicit cast (e.g. a generation's library.json snapshot) instead of the library file."""
    overrides = {k: v for k, v in (overrides or {}).items() if v is not None}
    S.obj(data, "", allowed=FILM_KEYS, required={"scenes"})
    S.get(data, "title", "", S.string, max_len=S.MAX_LABEL)
    S.get(data, "description", "", S.string, max_len=S.MAX_TEXT)
    S.get(data, "_about", "", S.string, max_len=S.MAX_TEXT)
    if "id" in data:
        film_id = S.string(data["id"], "id", min_len=1, max_len=63)
        if not ID_RE.match(film_id):
            S.fail("id", f"{film_id!r} must be lowercase letters, digits and '-' (it is used verbatim as the output folder)")
    else:
        stem = source.name.split(".")[0] if source else "film"
        film_id = re.sub(r"[^a-z0-9-]+", "-", stem.lower()).strip("-")[:63] or "film"
        if not ID_RE.match(film_id):
            S.fail("id", f"cannot derive an id from {stem!r}; set \"id\"")

    lib_path = S.get(data, "library", "", S.string, min_len=1, max_len=512)
    if lib_path and source:
        lib_path = (source.parent / lib_path).resolve()
    library = validate_library({"characters": library}, "library snapshot") if library is not None else load_library(settings, lib_path)

    out = dict(S.get(data, "output", "", S.obj, {}, allowed=OUTPUT_KEYS))
    for k in ("width", "height", "fps", "quality", "lipsync"):
        if k in overrides:
            out[k] = overrides[k]
    width = _int_dim(out.get("width", 1920), "output.width", 7680)
    height = _int_dim(out.get("height", 1080), "output.height", 4320)
    if width % 2 or height % 2:
        S.fail("output", f"resolution {width}x{height} must be even (H.264 4:2:0)")
    fps = S.integer(out.get("fps", 30), "output.fps", lo=1, hi=120)
    quality = S.string(out.get("quality", "looks"), "output.quality")
    if quality not in QUALITIES:
        S.fail("output.quality", f"must be one of {QUALITIES}")
    lipsync = S.string(out.get("lipsync", LIPSYNC_BACKENDS[0]), "output.lipsync")
    if lipsync not in LIPSYNC_BACKENDS:
        S.fail("output.lipsync", f"must be one of {LIPSYNC_BACKENDS}")
    canvas = S.get(data, "canvas", "", S.obj, {}, allowed=CANVAS_KEYS)
    cw = _int_dim(canvas.get("width", 1920), "canvas.width", 7680)
    ch = _int_dim(canvas.get("height", 1080), "canvas.height", 4320)
    if abs(cw / ch - width / height) > 0.01:
        S.fail("output", f"{width}x{height} must keep the canvas aspect ratio {cw}x{ch}")

    tr = S.get(data, "transition", "", S.obj, {"kind": "fade", "duration": 0.8}, allowed=TRANSITION_KEYS)
    kind = S.string(tr.get("kind", "fade"), "transition.kind")
    if kind not in TRANSITIONS:
        S.fail("transition.kind", f"must be one of {sorted(TRANSITIONS)}")
    tdur = S.number(tr.get("duration", 0.8), "transition.duration", lo=0, hi=3)
    if TRANSITIONS[kind] is None:
        tdur = 0.0                                    # a cut has no overlap; a given duration is ignored
    elif tdur == 0:
        S.fail("transition.duration", f'a "{kind}" needs a duration > 0; use "kind": "cut" for no transition')

    subtitles = S.get(data, "subtitles", "", S.boolean, True)
    poster_v = data.get("poster", 1.0)
    poster = None if poster_v is False else S.number(poster_v, "poster", lo=0, hi=86400)
    seed = S.get(data, "seed", "", S.integer, None, lo=0, hi=2**31 - 1)
    for card in ("intro", "outro"):
        if card in data:
            c = S.obj(data[card], card, allowed=CARD_KEYS)
            for k in ("title", "text", "cta", "logo", "color"):
                S.get(c, k, card, S.string, max_len=S.MAX_LABEL)
            S.get(c, "dur", card, S.number, lo=0, hi=60, lo_open=True)

    scenes_src = S.arr(data["scenes"], "scenes", min_len=1, max_len=MAX_SCENES)
    seen_ids, plans = set(), []
    for index, sc in enumerate(scenes_src):
        plans.append(_scene(sc, index, len(scenes_src), library, data, seed, (cw, ch), seen_ids))

    return FilmPlan(
        id=film_id, title=data.get("title", film_id), width=width, height=height, canvas=(cw, ch), fps=fps,
        quality=quality, transition=TRANSITIONS[kind], transition_duration=tdur,
        subtitles=subtitles, poster=poster, scenes=plans, library=library, source=source, overrides=overrides, lipsync=lipsync,
    )


def _scene(sc, index: int, count: int, library: dict, film: dict, seed, canvas, seen_ids) -> ScenePlan:
    p = f"scenes[{index}]"
    S.obj(sc, p, allowed=SCENE_KEYS, required={"characters", "script"})
    sid = S.get(sc, "id", p, S.string, f"scene{index + 1}", min_len=1, max_len=63)
    if not ID_RE.match(sid):
        S.fail(f"{p}.id", f"{sid!r} must be lowercase letters, digits and '-'")
    if sid in seen_ids:
        S.fail(f"{p}.id", f"duplicate scene id {sid!r}")
    seen_ids.add(sid)
    for k in ("music", "musicVolume"):
        if k in sc:
            S.fail(f"{p}.{k}", "music is not supported (the verifier models dialogue and per-action sound effects only: no music stem provenance or mix check)")
    for k in SCENE_PASSTHROUGH:
        if k in sc and sc[k] is None:
            S.fail(f"{p}.{k}", "must not be null")
    S.get(sc, "seed", p, S.integer, lo=0, hi=2**31 - 1)
    S.get(sc, "captions", p, S.boolean)
    S.get(sc, "background", p, S.obj)
    world = "foundryEnvironment" in sc
    if "cameraTrack" in sc and not world:
        S.fail(f"{p}.cameraTrack", "requires a Foundry environment")
    if world:
        env = foundry.validate_environment(sc["foundryEnvironment"], f"{p}.foundryEnvironment")
        if set(sc) & {"set", "background", "props", "camera", "layout", "sides", "marks", "sounds"}:
            S.fail(p, "Foundry environment cannot mix legacy layout, props, sounds or camera options")
        cw, ch = canvas
        aspect_w, aspect_h = (16, 9) if env["aspect"] == "16:9" else (9, 16)
        if cw * aspect_h != ch * aspect_w:
            S.fail(f"{p}.foundryEnvironment.aspect", "must match the canvas")
    if "props" in sc:
        for i, prop in enumerate(S.arr(sc["props"], f"{p}.props", max_len=64)):
            S.obj(prop, f"{p}.props[{i}]")
    if "camera" in sc and not isinstance(sc["camera"], (bool, dict, str)):
        S.fail(f"{p}.camera", f"must be true/false, an object or \"auto\", got {S.typename(sc['camera'])}")

    up = {k: copy.deepcopy(v) for k, v in sc.items() if k in SCENE_PASSTHROUGH}
    up["id"] = sid
    up["width"], up["height"] = canvas
    if "seed" not in up and seed is not None:
        up["seed"] = seed + index
    if index == 0 and film.get("intro"):
        up["intro"] = copy.deepcopy(film["intro"])
    if index == count - 1 and film.get("outro"):
        up["outro"] = copy.deepcopy(film["outro"])

    cast, chars, mechanical, appearances = {}, [], [], {}
    for n, placement in enumerate(S.arr(sc["characters"], f"{p}.characters", min_len=1, max_len=MAX_CHARS)):
        cp = f"{p}.characters[{n}]"
        if isinstance(placement, str):
            placement = {"name": placement}
        S.obj(placement, cp, required={"name"})
        name = S.string(placement["name"], f"{cp}.name", min_len=1, max_len=64)
        bad = sorted(set(placement) & IDENTITY_KEYS)
        if bad:
            S.fail(cp, f"{bad} come from the library (continuity); change library/characters.json instead")
        S.obj(placement, cp, allowed=PLACEMENT_KEYS)
        if name not in library:
            S.fail(f"{cp}.name", f"{name!r} is not in the character library ({', '.join(sorted(library))})")
        if name in cast:
            S.fail(f"{cp}.name", f"character {name!r} listed twice")
        S.get(placement, "x", cp, S.number, lo=-10000, hi=20000)
        lib = library[name]
        if world and ("foundry" not in lib or "mark" not in placement):
            S.fail(cp, "Foundry environment requires pinned native characters with named marks")
        if not world and "mark" in placement:
            S.fail(f"{cp}.mark", "requires a Foundry environment")
        is_mechanical = lib.get("foundry", {}).get("kind") == "mechanical"
        if is_mechanical:
            if not world:
                S.fail(cp, "mechanical actors require a Foundry environment")
            S.obj(placement, cp, allowed={"name", "mark", "steps"}, required={"mark", "steps"})
            mark = S.string(placement["mark"], f"{cp}.mark")
            if mark not in ("center", "partner", "seat", "interaction"):
                S.fail(f"{cp}.mark", "unsupported mechanical world mark")
            S.number(lib["height"], f"library.characters.{name}.height", lo=100, hi=300)
            steps = foundry.validate_mechanical_steps(placement["steps"], f"{cp}.steps")
            mechanical.append({"name": name, "ref": copy.deepcopy(lib["foundry"]), "mark": mark,
                               "height": lib["height"], "steps": copy.deepcopy(steps)})
            appearances[name] = copy.deepcopy(lib["foundry"])
            cast[name] = {"rig": foundry.identity(lib), "voice": None}
            continue
        if "steps" in placement:
            S.fail(f"{cp}.steps", "requires a mechanical actor")
        if "costume" in placement and "foundry" not in lib:
            S.fail(f"{cp}.costume", "requires a Foundry character; legacy wardrobe uses wears")
        entry = {"name": name}
        if lib.get("narrator"):
            entry["narrator"] = True
        else:
            if "foundry" in lib:
                allowed = {"name", "mark", "costume"} if world else {"name", "x", "z", "faces", "side", "costume"}
                if set(placement) - allowed:
                    S.fail(cp, "Foundry placement supports x/z/faces/side; use pinned wardrobe")
                if world:
                    mark = S.string(placement["mark"], f"{cp}.mark")
                    if mark not in ("center", "partner", "seat", "interaction"):
                        S.fail(f"{cp}.mark", "unsupported native world mark")
                    S.number(lib["height"], f"library.characters.{name}.height", lo=100, hi=350)
                effective = foundry.costume_pin(lib["foundry"], placement["costume"], f"{cp}.costume") if "costume" in placement else lib["foundry"]
                entry["foundry"] = copy.deepcopy(effective)
                appearances[name] = copy.deepcopy(effective)
            if lib.get("rig"):
                entry["id"] = lib["rig"]
            if lib.get("species"):
                entry["species"] = lib["species"]
            entry["height"] = lib["height"]
            if lib.get("wears") and "wears" not in placement:
                entry["wears"] = lib["wears"]
            entry.update({k: copy.deepcopy(v) for k, v in placement.items() if k not in ("name", "costume")})
        chars.append(entry)
        cast[name] = {"rig": foundry.identity(lib), "voice": lib.get("voice")}
    up["characters"] = chars
    if mechanical:
        if not chars:
            S.fail(f"{p}.characters", "a Foundry world needs at least one native actor")
        up["mechanicalCast"] = mechanical
    if "cameraTrack" in sc:
        foundry.validate_camera_track(sc["cameraTrack"], f"{p}.cameraTrack", mechanical)
    sounds = _sounds(sc["sounds"], f"{p}.sounds", cast) if "sounds" in sc else {}
    if sounds:
        up["sounds"] = copy.deepcopy(sounds)

    script_src = S.arr(sc["script"], f"{p}.script", min_len=1, max_len=MAX_TURNS)
    for n, turn in enumerate(script_src):
        _check_turn(turn, f"{p}.script[{n}]", False)
    script = copy.deepcopy(script_src)
    lines = []
    for n, turn in enumerate(_turns(script)):
        who = turn["who"]
        if who not in cast:
            S.fail(f"{p}.script", f"turn {n}: 'who' = {who!r} is not in this scene's characters")
        if library[who].get("foundry", {}).get("kind") == "mechanical":
            S.fail(f"{p}.script", f"turn {n}: mechanical actors use placement steps rather than dialogue turns")
        if "say" in turn and "audio" not in turn:
            lib = library[who]
            if "foundry" in lib and not foundry.human(lib["foundry"]):
                S.fail(f"{p}.script", f"turn {n}: Foundry non-human speech is not supported")
            if not lib.get("voice"):
                S.fail(f"{p}.script", f"turn {n}: {who!r} speaks but has no voice in the library")
            turn["say"] = turn["say"].strip()
            lines.append(Line(sid, who, turn["say"], lib["voice"], float(lib.get("speed", 1.0)), lib.get("lang", "en-us"), turn))
    up["script"] = script
    return ScenePlan(sid, index, up, lines, cast, sounds, appearances)


def _sounds(v, p: str, cast: dict) -> dict:
    """A8: validate a scene's "sounds" table and normalise every entry to {"file", "volume", "at"}. The compiler plays
    the file each time a matching action step starts (+ "at" s) at "volume" (linear, as HyperFrames' data-volume)."""
    S.obj(v, p)
    if not v:
        S.fail(p, "must not be empty (leave \"sounds\" out instead)")
    if len(v) > MAX_SOUNDS:
        S.fail(p, f"at most {MAX_SOUNDS} sounds per scene")
    out = {}
    for key, spec in v.items():
        kp = f"{p}.{key}"
        m = SOUND_KEY_RE.match(key) if isinstance(key, str) else None
        if not m:
            S.fail(kp, "the key must be an action name (\"bark\") or \"who.action\" (\"bella.bark\")")
        if m.group(1) is not None and m.group(1) not in cast:
            S.fail(kp, f"{m.group(1)!r} is not in this scene's characters")
        if isinstance(spec, str):
            spec = {"file": spec}
        S.obj(spec, kp, allowed={"file", "volume", "at"}, required={"file"})
        f = S.string(spec["file"], f"{kp}.file", min_len=1, max_len=512)
        vol = S.get(spec, "volume", kp, S.number, 1.0, lo=0.0, hi=1.0, lo_open=True)
        at = S.get(spec, "at", kp, S.number, 0.0, lo=0.0, hi=10.0)
        out[key] = {"file": f, "volume": float(vol), "at": float(at)}
    return out


def load(path: str | Path, settings: Settings, overrides: dict | None = None) -> FilmPlan:
    p = Path(path).resolve()
    if not p.is_file():
        raise AetherError(f"screenplay not found: {p}")
    data = S.load_file(p, f"screenplay {p.name}")
    try:
        return parse(data, settings, source=p, overrides=overrides)
    except S.SchemaError as exc:
        raise S.SchemaError(f"screenplay {p.name}: {exc}") from None
