"""Independent expected schedule of a produced film (A4 / AC-16, AC-13, INV-06, INV-07).

Built BEFORE looking at the rendered film, from four sources that the renderer does not control:
  * the generation's own screenplay.json, re-validated with its library.json snapshot and recorded CLI overrides
    (who says what, in which scene, with which library voice; transition; subtitle policy);
  * each scene's compiled composition (scenes/<id>/index.html): the authored duration (data-duration) and the
    <audio> clip schedule the compiler wrote (src, data-start, data-duration);
  * the compiler's timings.json (line start/end/text);
  * the source WAV files (sample counts, sample rate, SHA-256) and the recomputed speech keys, which bind each
    WAV to its line's text/voice/speed/lang and the recorded TTS identity.

Frame arithmetic is exact (fractions.Fraction from the decimal strings the compiler wrote):
  scene frames  N_i = ceil(D_i * fps)                     (HyperFrames renders every frame that starts before D_i)
  blend frames  B   = transition_duration * fps            (exact when integral; otherwise rounded, +-1 frame tolerance)
  film frames       = sum(N_i) - (n - 1) * B
  scene offset  O_i = sum_{j<i} (N_j - B) / fps
The rendered part durations recorded in the manifest are never used to derive these expectations.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path

from . import screenplay, tts
from .util import read_json, sha256_file, stable_hash

DURATION_TOL = 1e-6        # compiler timings.json duration vs data-duration (same number, two encodings)
START_TOL = 0.0051         # compiler writes <audio data-start> rounded to 0.01 s
LENGTH_TOL = 0.0101        # timings end-start and <audio data-duration> vs WAV length (0.01 s rounding)


class LegacyManifest(Exception):
    """A manifest without the A4 evidence (v0.1 or A2/A3 schema): some expectations cannot be built."""


@dataclass
class ExpLine:
    index: int                 # film order of the screenplay (scene order, then turn order)
    scene: str
    who: str
    text: str
    voice: str
    rel_start: float           # seconds from scene start (compiler timings)
    rel_end: float
    start: float               # seconds in the film
    end: float
    clip_src: str | None = None        # composition-relative WAV name
    clip_start: float | None = None    # scene-relative data-start
    clip_length: float | None = None   # scene-relative data-duration
    wav: Path | None = None
    wav_samples: int | None = None
    wav_rate: int | None = None
    narrator: bool = False
    gain: float = 1.0                  # weight in the expected mix (A8: sound effects carry their volume)


@dataclass
class ExpSfx:
    """A8: one compiled sound-effect clip (<audio id="sound-N">), bound to the declared sound(s) whose file it plays."""
    scene: str
    clip_id: str
    clip_src: str                      # composition-relative file name
    clip_start: float                  # scene-relative data-start
    clip_length: float
    volume: float                      # data-volume (linear)
    keys: list                         # declared "sounds" keys whose file has these bytes (and this volume)
    start: float = 0.0                 # seconds in the film
    wav: Path | None = None
    sha256: str | None = None
    gain: float = 1.0                  # = volume (the expected-mix weight)


@dataclass
class ExpScene:
    id: str
    index: int
    duration: Fraction         # authored (data-duration)
    frames: int
    offset_frames: int
    fps: int
    evidence: Path
    cast: dict
    captions: bool
    lines: list[ExpLine] = field(default_factory=list)
    sounds: dict = field(default_factory=dict)        # A8: declared key -> {"file", "volume", "at", "sha256"}
    sfx: list[ExpSfx] = field(default_factory=list)   # A8: compiled sound-effect clips
    world: dict | None = None
    mechanical: list[dict] = field(default_factory=list)
    world_offset: float = 0.0
    appearances: dict = field(default_factory=dict)

    @property
    def offset(self) -> float:
        return self.offset_frames / self.fps


@dataclass
class Expected:
    fps: int
    width: int
    height: int
    canvas: tuple[int, int]
    blend: float
    blend_frames: int
    blend_exact: bool
    frames: int
    scenes: list[ExpScene]
    subtitles: bool
    poster: float | None
    library: dict
    problems: list[str] = field(default_factory=list)
    sfx_problems: list[str] = field(default_factory=list)   # A8: reported by the "sfx" check
    facts: list[dict] = field(default_factory=list)
    schema: int = 3
    lipsync_requested: str = "auto"    # re-derived from the screenplay + recorded overrides (A5)
    lipsync_record: dict | None = None # the manifest's claim (schema >= 4), checked by verify._check_cues

    @property
    def duration(self) -> float:
        return self.frames / self.fps

    @property
    def lines(self) -> list[ExpLine]:
        return [ln for sc in self.scenes for ln in sc.lines]

    @property
    def sfx(self) -> list[ExpSfx]:
        return [x for sc in self.scenes for x in sc.sfx]

    @property
    def sounds_declared(self) -> bool:
        return any(sc.sounds for sc in self.scenes)

    def blend_windows(self) -> list[tuple[int, int]]:
        """Film frame ranges [a, b) where two scenes are mixed by the transition."""
        return [(sc.offset_frames, sc.offset_frames + self.blend_frames) for sc in self.scenes[1:]] if self.blend_frames else []


class _CompParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root: dict | None = None
        self.audio: list[dict] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if self.root is None and "data-composition-id" in a:
            self.root = a
        if tag == "audio":
            self.audio.append(a)
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])


def parse_composition(index_html: Path) -> dict:
    p = _CompParser()
    p.feed(index_html.read_text(encoding="utf-8"))
    if p.root is None:
        raise ValueError(f"{index_html}: no element with data-composition-id")
    return {"id": p.root.get("data-composition-id"), "duration": p.root.get("data-duration"),
            "width": p.root.get("data-width"), "height": p.root.get("data-height"), "audio": p.audio, "scripts": p.scripts}


def _frac(text: str, what: str) -> Fraction:
    if not isinstance(text, str) or not re.fullmatch(r"\d+(\.\d+)?", text.strip()):
        raise ValueError(f"{what}: {text!r} is not a plain decimal")
    return Fraction(text.strip())


def scene_frames(duration: Fraction, fps: int) -> int:
    return math.ceil(duration * fps)


def _declared_sounds(sp, ms: dict, problems: list) -> dict:
    """Declared sounds of one scene: the screenplay's table (key -> file/volume/at) with each key's file digest from the
    manifest's asset records (every field that referenced the snapshot). A declared key without a digest is a problem."""
    if not sp.sounds:
        return {}
    by_field = {}
    for a in ms.get("assets") or []:
        for f in a.get("fields") or [a.get("field")]:
            by_field[f] = a
    out = {}
    for key, spec in sp.sounds.items():
        rec = by_field.get(f"scenes[{sp.index}].sounds.{key}.file")
        if rec is None or not isinstance(rec.get("sha256"), str):
            problems.append(f"scene {sp.id}: declared sound {key!r} has no recorded file digest in the manifest")
            continue
        out[key] = {**spec, "sha256": rec["sha256"], "name": Path(rec.get("name", "")).name}
    return out


def _sfx_clips(sp, ev: Path, tags: list, declared: dict, scene_dur: float, scene_off: float, problems: list) -> list:
    """Every compiled sound clip must play the bytes of a declared sound at that sound's volume, inside the scene, for
    the WAV's length. (WHEN it must play is checked against the runtime's action steps by verify's "sfx" check.)"""
    out = []
    digests = {}
    for a in tags:
        cid, name = a.get("id", ""), Path(a.get("src", "")).name
        where = f"scene {sp.id} {cid}"
        try:
            start, length, vol = float(a.get("data-start", "")), float(a.get("data-duration", "")), float(a.get("data-volume", "1") or 1)
        except ValueError:
            problems.append(f"{where}: unreadable data-start/data-duration/data-volume")
            continue
        wav = ev / name
        if not name or not wav.is_file():
            problems.append(f"{where}: sound file {name!r} is not in the generation")
            continue
        if name not in digests:
            digests[name] = sha256_file(wav)
        sha = digests[name]
        keys = [k for k, d in declared.items() if d["sha256"] == sha]
        if not keys:
            problems.append(f"{where}: {name} is not the file of any declared sound")
            continue
        keys_v = [k for k in keys if abs(float(f"{declared[k]['volume']:g}") - vol) <= 1e-9]
        if not keys_v:
            problems.append(f"{where}: volume {vol:g} is not the declared volume of {keys} ({[declared[k]['volume'] for k in keys]})")
            continue
        if not (0 <= start < scene_dur + LENGTH_TOL):
            problems.append(f"{where}: starts at {start:.3f} s, outside the {scene_dur:.3f} s scene")
        import soundfile as sf

        info = sf.info(str(wav))
        wlen = info.frames / info.samplerate
        if abs(length - wlen) > LENGTH_TOL:
            problems.append(f"{where}: data-duration {length:.3f} s != WAV length {wlen:.3f} s")
        out.append(ExpSfx(sp.id, cid, name, start, length, vol, keys_v, scene_off + start, wav, sha, vol))
    return out


def build(gen: Path, mf: dict) -> Expected:
    """Expected schedule for the generation folder `gen` with manifest `mf`. Problems found while building it
    (plan/compiler/WAV disagreements) are collected in Expected.problems; missing evidence raises LegacyManifest."""
    gen = Path(gen)
    if mf.get("schema", 1) < 3:
        raise LegacyManifest(f"manifest schema {mf.get('schema', 1)} predates A4 evidence (no source clips / runtime in the generation)")
    for need in ("screenplay.json", "library.json"):
        if not (gen / need).is_file():
            raise LegacyManifest(f"{need} is missing from the generation")
    lib = read_json(gen / "library.json").get("characters")
    film = mf["film"]
    plan = screenplay.parse(read_json(gen / "screenplay.json"), None, source=None, library=lib,
                            overrides=film.get("overrides") or {})
    problems: list[str] = []
    from .foundry import pin_record
    appearance_pins = {sc.id: {name: pin_record(pin) for name, pin in sc.appearances.items()}
                       for sc in plan.scenes if sc.appearances}
    changed_costume = any(pin != plan.library[name].get("foundry")
                          for sc in plan.scenes for name, pin in sc.appearances.items())
    if "appearance_pins" in mf:
        if mf["appearance_pins"] != appearance_pins:
            problems.append("manifest appearance_pins differ from the screenplay/library")
    elif changed_costume:
        problems.append("manifest appearance_pins missing for intentional scene costumes")
    sfx_problems: list[str] = []
    fps = plan.fps
    for k, v in (("width", plan.width), ("height", plan.height), ("fps", plan.fps)):
        if film.get(k) != v:
            problems.append(f"manifest film.{k}={film.get(k)!r} but the screenplay (with recorded overrides) gives {v!r}")
    blend_q = Fraction(str(plan.transition_duration)) * fps if plan.transition else Fraction(0)
    blend_frames, blend_exact = round(blend_q), blend_q.denominator == 1
    m_scenes = mf.get("scenes", [])
    if [s["id"] for s in m_scenes] != [s.id for s in plan.scenes]:
        problems.append(f"manifest scenes {[s['id'] for s in m_scenes]} != screenplay scenes {[s.id for s in plan.scenes]}")
    tts_identity = (mf.get("provenance") or {}).get("tts")
    scenes: list[ExpScene] = []
    offset, index = 0, 0
    for sp, ms in zip(plan.scenes, m_scenes):
        ev = gen / ms.get("evidence", f"scenes/{sp.id}")
        if not (ev / "index.html").is_file() or not (ev / "timings.json").is_file():
            raise LegacyManifest(f"scene {sp.id}: composition evidence missing ({ev.relative_to(gen).as_posix()})")
        comp = parse_composition(ev / "index.html")
        timings = read_json(ev / "timings.json")
        dur = _frac(comp["duration"] or "", f"scene {sp.id} data-duration")
        if abs(float(timings.get("duration", -1)) - float(dur)) > DURATION_TOL:
            problems.append(f"scene {sp.id}: timings.json duration {timings.get('duration')} != composition data-duration {comp['duration']}")
        if comp["id"] != sp.id:
            problems.append(f"scene {sp.id}: composition id is {comp['id']!r}")
        frames = scene_frames(dur, fps)
        cap = bool(sp.upstream.get("captions", False))
        esc = ExpScene(sp.id, sp.index, dur, frames, offset, fps, ev, sp.cast, cap)
        esc.world = sp.upstream.get("foundryEnvironment")
        esc.mechanical = sp.upstream.get("mechanicalCast", [])
        esc.world_offset = float(sp.upstream["intro"].get("dur", 2.6)) if sp.upstream.get("intro") else 0.0
        esc.appearances = sp.appearances
        t_lines = timings.get("lines", [])
        if len(t_lines) != len(sp.lines):
            problems.append(f"scene {sp.id}: the compiler timed {len(t_lines)} line(s), the screenplay has {len(sp.lines)}")
        speech = ms.get("speech", [])
        if len(speech) != len(sp.lines):
            problems.append(f"scene {sp.id}: manifest lists {len(speech)} speech clip(s) for {len(sp.lines)} line(s)")
        sfx_tags = [a for a in comp["audio"] if a.get("id", "").startswith("sound-")]     # A8: upstream place_sounds()
        line_tags = [a for a in comp["audio"] if not a.get("id", "").startswith("sound-")]
        audio = {Path(a.get("src", "")).name: a for a in line_tags}
        if len(audio) != len(line_tags):
            problems.append(f"scene {sp.id}: duplicate <audio> sources")
        esc.sounds = _declared_sounds(sp, ms, sfx_problems)
        esc.sfx = _sfx_clips(sp, ev, sfx_tags, esc.sounds, float(dur), offset / fps, sfx_problems)
        used = set()
        for n, (ln, tl) in enumerate(zip(sp.lines, t_lines)):
            where = f"scene {sp.id} line {n + 1}"
            if str(tl.get("text", "")).strip() != ln.text:
                problems.append(f"{where}: compiled text {tl.get('text')!r} != screenplay {ln.text!r}")
            rs, re_ = float(tl["start"]), float(tl["end"])
            if not (0 <= rs < re_ <= float(dur) + LENGTH_TOL):
                problems.append(f"{where}: compiled window {rs:.3f}-{re_:.3f} s is outside the {float(dur):.3f} s scene")
            e = ExpLine(index, sp.id, ln.who, ln.text, ln.voice, rs, re_, offset / fps + rs, offset / fps + re_,
                        narrator=bool(plan.library.get(ln.who, {}).get("narrator")))
            index += 1
            if n < len(speech):
                clip = speech[n]
                name = Path(clip.get("file", "")).name
                e.clip_src = name
                if clip.get("who") != ln.who or not name.startswith(f"{ln.who}-"):
                    problems.append(f"{where}: speech clip {name!r} (who={clip.get('who')!r}) is not {ln.who!r}'s")
                if clip.get("voice") != ln.voice:
                    problems.append(f"{where}: synthesized with voice {clip.get('voice')!r}, library voice is {ln.voice!r}")
                if tts_identity is not None:
                    key = tts.speech_key(ln.text, ln.voice, ln.speed, ln.lang, tts_identity)
                    if clip.get("key") != key or not name.endswith(f"-{key[:24]}.wav"):
                        problems.append(f"{where}: speech key does not match this line's text/voice/speed/lang and the recorded TTS identity")
                else:
                    problems.append(f"{where}: no recorded TTS identity; speech binding unverified")
                a = audio.get(name)
                if a is None:
                    problems.append(f"{where}: the composition has no <audio> clip for {name}")
                else:
                    used.add(name)
                    try:
                        e.clip_start, e.clip_length = float(a.get("data-start", "")), float(a.get("data-duration", ""))
                    except ValueError:
                        problems.append(f"{where}: unreadable <audio> data-start/data-duration")
                    else:
                        if abs(e.clip_start - rs) > START_TOL:
                            problems.append(f"{where}: <audio> starts at {e.clip_start:.3f} s, the line at {rs:.3f} s")
                wav = ev / name
                if not wav.is_file():
                    problems.append(f"{where}: source clip {name} is not in the generation")
                else:
                    import soundfile as sf

                    info = sf.info(str(wav))
                    e.wav, e.wav_samples, e.wav_rate = wav, int(info.frames), int(info.samplerate)
                    if clip.get("sha256") and sha256_file(wav) != clip["sha256"]:
                        problems.append(f"{where}: {name} bytes differ from the manifest digest")
                    length = e.wav_samples / e.wav_rate
                    if abs((re_ - rs) - length) > LENGTH_TOL:
                        problems.append(f"{where}: compiled line length {re_ - rs:.3f} s != WAV length {length:.3f} s")
                    if e.clip_length is not None and abs(e.clip_length - length) > LENGTH_TOL:
                        problems.append(f"{where}: <audio> data-duration {e.clip_length:.3f} s != WAV length {length:.3f} s")
            esc.lines.append(e)
        extra = sorted(set(audio) - used)
        if extra:
            problems.append(f"scene {sp.id}: <audio> clips not belonging to any screenplay line or declared sound: {extra} (music is not supported)")
        scenes.append(esc)
        offset += frames - blend_frames
    total = sum(s.frames for s in scenes) - blend_frames * max(0, len(scenes) - 1)
    if plan.transition and len(scenes) > 1 and blend_frames * 2 >= min(s.frames for s in scenes):
        problems.append(f"transition of {blend_frames} frames is too long for the shortest scene")
    return Expected(fps, plan.width, plan.height, plan.canvas, plan.transition_duration if plan.transition else 0.0, blend_frames, blend_exact,
                    total, scenes, plan.subtitles, plan.poster, plan.library, problems, sfx_problems, schema=mf.get("schema", 1),
                    lipsync_requested=plan.lipsync, lipsync_record=mf.get("lipsync"))
