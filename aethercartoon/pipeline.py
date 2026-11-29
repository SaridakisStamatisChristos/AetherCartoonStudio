"""The production pipeline: screenplay -> speech -> compile -> render -> normalize -> assemble -> verify.

Every stage is keyed by the full SHA-256 of its effective inputs (A2): the stage version, the upstream key,
the bytes of every referenced asset, the content fingerprint of character-skill-build, the tool identities
(browser, Rhubarb, HyperFrames + Node, FFmpeg) and the TTS runtime. Objects are validated before they are
published (full decode + expected streams) and re-validated on every hit (digest + metadata); corrupt or
inconsistent entries are quarantined and only their stage and descendants are rebuilt.

  speech     cache/speech/<key>.wav     (tts.SpeechEngine)
  compile    build/<film>/<scene>/composition   + .aether-compile.json (key + SHA-256 of every file)
  render     cache/renders/<key>.mp4
  normalize  cache/parts/<key>.mp4
  film       outputs/<film>/film.mp4 (+ .srt, .jpg, manifest.json, verify.json)

`force=True` reads no cache at any stage (speech included); it still publishes validated results.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, assets
from .cache import CacheStore, media_meta_unchanged, validate_media
from .config import AetherError, Settings
from .provenance import Provenance
from .screenplay import FilmPlan, ScenePlan
from .tts import SpeechEngine
from .util import ffprobe, read_json, run, sha256_file, srt_stamp, stable_hash, write_json

STAGE_VERSION = {"compile": 2, "render": 2, "normalize": 2, "film": 2}
STAMP = ".aether-compile.json"


def log(msg: str) -> None:
    print(msg, flush=True)


def _unique(path: Path, suffix: str) -> Path:
    """A per-attempt temporary sibling: never shared with another process or attempt."""
    return path.with_name(f".{path.name}.{os.getpid()}.{time.monotonic_ns()}{suffix}")


@dataclass
class SceneResult:
    id: str
    composition: Path
    timings: dict
    compile_key: str
    render_key: str
    part_key: str
    part: Path
    duration: float
    speech: list = field(default_factory=list)
    reused: dict = field(default_factory=dict)
    assets: list = field(default_factory=list)


class Producer:
    def __init__(self, settings: Settings, *, force: bool = False, dry_run: bool = False, mode: str = "strict"):
        self.s = settings
        self.force = force
        self.dry_run = dry_run
        self.mode = mode
        self.speech = SpeechEngine(settings, force=force)
        self.renders = CacheStore(settings.cache_dir, "renders", ".mp4")
        self.parts = CacheStore(settings.cache_dir, "parts", ".mp4")
        self.env = settings.env()
        self.prov: Provenance | None = None

    # ------------------------------------------------------------------------------------------ #
    def produce(self, plan: FilmPlan, out_dir: Path | None = None) -> dict:
        t0 = time.perf_counter()
        char_root = self.s.require_char_root()
        self.prov = Provenance(self.s, self.mode)
        self.prov.check()
        for p in self.prov.problems:
            log(f"  ! dev mode: {p}")
        out_dir = Path(out_dir or self.s.output_dir / plan.id)
        build_root = self.s.build_dir / plan.id
        self.preflight(plan)
        logs = out_dir / "logs"
        log(f"film {plan.id!r}: {len(plan.scenes)} scene(s) -> {out_dir}  [{plan.width}x{plan.height} @ {plan.fps} fps, quality {plan.quality}"
            f"{', OFFLINE' if self.s.offline else ''}{', DEV (not release-qualified)' if not self.prov.release_qualified else ''}]")

        results = []
        for sc in plan.scenes:
            log(f"[{sc.index + 1}/{len(plan.scenes)}] scene {sc.id}")
            speech = self._speech(sc)
            comp_dir, timings, ckey, c_reused, snap = self._compile(sc, plan, build_root / sc.id, char_root, speech, logs)
            if self.dry_run:
                results.append(SceneResult(sc.id, comp_dir, timings, ckey, "", "", Path(), timings.get("duration", 0), speech, {"compile": c_reused}, snap))
                continue
            rkey, raw, r_reused = self._render(comp_dir, ckey, plan, bool(sc.lines), logs)
            pkey, part, p_reused = self._normalize(raw, rkey, plan, logs)
            dur = ffprobe(part)["duration"]
            results.append(SceneResult(sc.id, comp_dir, timings, ckey, rkey, pkey, part, dur, speech,
                                       {"compile": c_reused, "render": r_reused, "normalize": p_reused}, snap))
        if self.dry_run:
            log("dry run: speech and compositions are ready; nothing rendered")
            return {"dry_run": True, "scenes": [r.id for r in results]}

        film = self._assemble(plan, results, out_dir, logs)
        manifest = self._manifest(plan, results, film, time.perf_counter() - t0)
        write_json(out_dir / "manifest.json", manifest)
        log(f"film -> {film['path']}  ({film['duration']:.1f} s, {time.perf_counter() - t0:.0f} s wall)")
        return manifest

    def preflight(self, plan: FilmPlan) -> None:
        """Fail before any synthesis/compile/render work if a speaking character's voice is unknown."""
        needed = {(ln.who, ln.voice) for sc in plan.scenes for ln in sc.lines}
        if not needed:
            return
        known = set(self.speech.voices())
        bad = sorted(f"{who} -> {voice}" for who, voice in needed if voice not in known)
        if bad:
            raise AetherError(f"unknown Kokoro voice(s) in the character library: {', '.join(bad)} (see: aether voices)")

    # ------------------------------------------------------------------------------------------ #
    def _speech(self, sc: ScenePlan) -> list:
        clips = []
        for line in sc.lines:
            clip = self.speech.speak(line.text, line.voice, line.speed, line.lang)
            clips.append({"who": line.who, "voice": clip.voice, "key": clip.key, "file": f"voice/{line.who}-{clip.key[:24]}.wav",
                          "duration_s": clip.duration, "frames": clip.meta.get("frames"), "sample_rate": clip.sample_rate,
                          "sha256": sha256_file(clip.path), "cached": clip.cached, "text": line.text, "rms_dbfs": clip.meta.get("rms_dbfs")})
            log(f"    speech {'cached' if clip.cached else 'new   '} {line.who:<9} {clip.voice:<10} {clip.duration:5.2f}s  {line.text[:60]}")
        return clips

    def _compile(self, sc: ScenePlan, plan: FilmPlan, work: Path, char_root: Path, speech: list, logs: Path):
        upstream = copy.deepcopy(sc.upstream)
        turns = [t for e in upstream["script"] for t in (e["together"] if "together" in e else [e])]
        spoken = [t for t in turns if "say" in t and "audio" not in t]
        if len(spoken) != len(speech):
            raise AetherError(f"internal: {len(spoken)} spoken turns but {len(speech)} speech clips in scene {sc.id}")
        for turn, clip in zip(spoken, speech):
            turn["audio"] = clip["file"]
        base = plan.source.parent if plan.source else Path.cwd()
        snap = assets.snapshot(upstream, sc.index, base, [base, *self.s.asset_roots])
        key = stable_hash({"v": STAGE_VERSION["compile"], "engine": __version__, "scene": upstream,
                           "assets": [[a.field, a.sha256] for a in snap], "speech": [c["sha256"] for c in speech],
                           "deps": self.prov.compile_inputs()})
        comp = work / "composition"
        if not self.force and self._composition_valid(comp, key):
            log(f"    compile cached ({key[:10]})")
            return comp, read_json(comp / "timings.json"), key, True, self._asset_records(snap)

        work.mkdir(parents=True, exist_ok=True)
        src, tmp_comp = _unique(work / "src", ""), _unique(comp, "")
        t = time.perf_counter()
        try:
            (src / "voice").mkdir(parents=True)
            for clip in speech:
                shutil.copyfile(self.speech.store.path(clip["key"]), src / clip["file"])
                if sha256_file(src / clip["file"]) != clip["sha256"]:
                    raise AetherError(f"speech object changed while staging: {clip['file']}")
            assets.write(snap, src)
            write_json(src / "scene.json", upstream)
            proc = run([sys.executable, char_root / "tools" / "scene.py", src / "scene.json", "--force", "-o", tmp_comp],
                       cwd=char_root, env=self.env, log=logs / f"{sc.id}.compile.log", what=f"scene.py ({sc.id})")
            for line in proc.stdout.splitlines():
                if line.startswith("  !"):
                    log(f"    upstream note:{line[1:]}")
            if self.s.offline:
                self._audit_offline(tmp_comp)
            files = {f.relative_to(tmp_comp).as_posix(): sha256_file(f) for f in sorted(tmp_comp.rglob("*")) if f.is_file()}
            if "index.html" not in files or "timings.json" not in files:
                raise AetherError(f"scene.py ({sc.id}) produced no index.html/timings.json")
            write_json(tmp_comp / STAMP, {"key": key, "files": files})
            if comp.exists():
                shutil.rmtree(comp)                      # engine-owned build folder (never a user file)
            os.replace(tmp_comp, comp)
            final_src = work / "src"
            if final_src.exists():
                shutil.rmtree(final_src)
            os.replace(src, final_src)
        finally:
            for d in (src, tmp_comp):
                if d.exists():
                    shutil.rmtree(d, ignore_errors=True)
        timings = read_json(comp / "timings.json")
        log(f"    compile done {time.perf_counter() - t:.1f}s -> {timings.get('duration')} s, {len(timings.get('lines', []))} line(s)")
        return comp, timings, key, False, self._asset_records(snap)

    @staticmethod
    def _asset_records(snap) -> list:
        return [{"field": a.field, "source": a.source, "sha256": a.sha256, "bytes": a.size, "name": a.name} for a in snap]

    @staticmethod
    def _composition_valid(comp: Path, key: str) -> bool:
        """A compiled composition is reused only if its stamp has this key and every file still has its digest."""
        try:
            rec = read_json(comp / STAMP)
        except (OSError, ValueError):
            return False
        if not isinstance(rec, dict) or rec.get("key") != key or not isinstance(rec.get("files"), dict):
            return False
        present = {f.relative_to(comp).as_posix() for f in comp.rglob("*") if f.is_file() and f.name != STAMP}
        if present != set(rec["files"]):
            return False
        return all(sha256_file(comp / rel) == digest for rel, digest in rec["files"].items())

    def _audit_offline(self, comp: Path) -> None:
        html = (comp / "index.html").read_text(encoding="utf-8")
        ext = sorted(set(re.findall(r"""(?:src|href)\s*=\s*["'](https?://[^"']+)""", html)))
        if ext:
            raise AetherError(f"offline mode: {comp / 'index.html'} references network assets: {ext[:5]}")

    def _render(self, comp: Path, ckey: str, plan: FilmPlan, need_audio: bool, logs: Path):
        key = stable_hash({"v": STAGE_VERSION["render"], "compile": ckey, "fps": plan.fps, "quality": plan.quality,
                           "canvas": list(plan.canvas), "deps": self.prov.render_inputs()})
        if not self.force and self.renders.lookup(key, media_meta_unchanged):
            log(f"    render cached ({key[:10]})")
            return key, self.renders.path(key), True
        self.renders.dir.mkdir(parents=True, exist_ok=True)
        tmp = _unique(self.renders.path(key), ".partial.mp4")
        # The renderer writes its own work files into the project folder; render a disposable copy so the
        # compiled composition stays byte-identical to its stamp (otherwise every warm run would recompile).
        stage = _unique(comp, ".render")
        t = time.perf_counter()
        log(f"    render  HyperFrames {self.s.hyperframes_version} ...")
        try:
            shutil.copytree(comp, stage, ignore=shutil.ignore_patterns(STAMP))
            run([self.s.npx(), "--yes", f"hyperframes@{self.s.hyperframes_version}", "render", "--fps", str(plan.fps), "--quality", plan.quality,
                 "-o", tmp, "."], cwd=stage, env=self.env, log=logs / f"{comp.parent.name}.render.log",
                what=f"HyperFrames render ({comp.parent.name})", tail=1200)
            meta = validate_media(tmp, need_audio=need_audio, fps=plan.fps)
            self.renders.publish(key, tmp, meta, {"compile": ckey})
        finally:
            if tmp.exists():
                tmp.unlink()
            shutil.rmtree(stage, ignore_errors=True)
        log(f"    render  done {time.perf_counter() - t:.0f}s")
        return key, self.renders.path(key), False

    def _normalize(self, raw: Path, rkey: str, plan: FilmPlan, logs: Path):
        key = stable_hash({"v": STAGE_VERSION["normalize"], "render": rkey, "w": plan.width, "h": plan.height, "fps": plan.fps,
                           "ffmpeg": self.prov.ffmpeg_inputs()})
        if not self.force and self.parts.lookup(key, media_meta_unchanged):
            return key, self.parts.path(key), True
        self.parts.dir.mkdir(parents=True, exist_ok=True)
        info = ffprobe(raw)
        tmp = _unique(self.parts.path(key), ".partial.mp4")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", raw]
        if not info["audio"]:
            cmd += ["-f", "lavfi", "-t", f"{info['duration']:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        vf = f"scale={plan.width}:{plan.height}:flags=lanczos,fps={plan.fps},format=yuv420p"
        cmd += ["-map", "0:v", "-map", "0:a" if info["audio"] else "1:a", "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", "-f", "mp4", tmp]
        try:
            run(cmd, env=self.env, log=logs / "ffmpeg.log", what="FFmpeg normalize")
            meta = validate_media(tmp, need_audio=True, width=plan.width, height=plan.height, fps=plan.fps)
            self.parts.publish(key, tmp, meta, {"render": rkey})
        finally:
            if tmp.exists():
                tmp.unlink()
        return key, self.parts.path(key), False

    # ------------------------------------------------------------------------------------------ #
    def _assemble(self, plan: FilmPlan, results: list[SceneResult], out_dir: Path, logs: Path) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        film = out_dir / "film.mp4"
        blend = plan.transition_duration if plan.transition else 0.0
        if blend and len(results) > 1 and blend * 2 >= min(r.duration for r in results):
            raise AetherError(f"transition {blend}s is too long for the shortest scene")
        key = stable_hash({"v": STAGE_VERSION["film"], "parts": [r.part_key for r in results], "t": plan.transition, "d": blend,
                           "fps": plan.fps, "ffmpeg": self.prov.ffmpeg_inputs()})
        stamp = out_dir / ".aether-film.json"
        if not self.force and self._film_valid(film, stamp, key):
            log("film    cached")
        else:
            tmp = _unique(film, ".partial.mp4")
            inputs = sum((["-i", r.part] for r in results), [])
            if len(results) == 1:
                cmd = ["ffmpeg", "-y", "-v", "error", "-i", results[0].part, "-c", "copy", "-movflags", "+faststart", "-f", "mp4", tmp]
            elif plan.transition:
                chain, v, a, offset = [], "[0:v]", "[0:a]", 0.0
                for i in range(1, len(results)):
                    offset += results[i - 1].duration - blend
                    chain.append(f"{v}[{i}:v]xfade=transition={plan.transition}:duration={blend:g}:offset={offset:.3f}[v{i}]")
                    chain.append(f"{a}[{i}:a]acrossfade=d={blend:g}[a{i}]")
                    v, a = f"[v{i}]", f"[a{i}]"
                cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(chain), "-map", v, "-map", a]
            else:
                chain = "".join(f"[{i}:v][{i}:a]" for i in range(len(results))) + f"concat=n={len(results)}:v=1:a=1[v][a]"
                cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", chain, "-map", "[v]", "-map", "[a]"]
            if len(results) > 1:
                cmd += ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(plan.fps), "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", "-f", "mp4", tmp]
            log("film    assembling with FFmpeg ...")
            try:
                run(cmd, env=self.env, log=logs / "ffmpeg.log", what="FFmpeg assemble")
                validate_media(tmp, need_audio=True, width=plan.width, height=plan.height, fps=plan.fps)
                if stamp.exists():
                    stamp.unlink()                       # never leave a stamp describing other bytes
                os.replace(tmp, film)
                write_json(stamp, {"key": key, "sha256": sha256_file(film)})
            finally:
                if tmp.exists():
                    tmp.unlink()

        # Subtitles + scene offsets in film time.
        entries, offsets, start = [], [], 0.0
        for r in results:
            offsets.append(round(start, 3))
            for ln in r.timings.get("lines", []):
                entries.append((start + float(ln["start"]), start + float(ln["end"]), str(ln["text"]), r.id))
            start += r.duration - blend
        srt = None
        if plan.subtitles:
            srt = out_dir / "film.srt"
            with open(srt, "w", encoding="utf-8") as fh:
                for n, (b, e, text, _) in enumerate(entries, 1):
                    fh.write(f"{n}\n{srt_stamp(b)} --> {srt_stamp(e)}\n{text}\n\n")
        poster = None
        film_duration = ffprobe(film)["duration"]
        if plan.poster is not None and plan.poster >= film_duration:
            raise AetherError(f"poster: {plan.poster:g} s is not inside the {film_duration:.2f} s film")
        if plan.poster is not None:
            poster = out_dir / "film.jpg"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{plan.poster:g}", "-i", film, "-frames:v", "1", "-q:v", "2", poster],
                log=logs / "ffmpeg.log", what="poster")
        info = ffprobe(film)
        return {"path": str(film), "srt": srt and str(srt), "poster": poster and str(poster), "duration": info["duration"], "probe": info,
                "sha256": sha256_file(film), "scene_offsets": offsets,
                "lines": [{"start": round(b, 3), "end": round(e, 3), "text": t, "scene": s} for b, e, t, s in entries],
                "expected_duration": round(sum(r.duration for r in results) - blend * (len(results) - 1), 3)}

    @staticmethod
    def _film_valid(film: Path, stamp: Path, key: str) -> bool:
        try:
            rec = read_json(stamp)
        except (OSError, ValueError):
            return False
        return isinstance(rec, dict) and rec.get("key") == key and film.is_file() and sha256_file(film) == rec.get("sha256")

    def _manifest(self, plan: FilmPlan, results, film: dict, wall: float) -> dict:
        cast = {}
        for sc in plan.scenes:
            for name, c in sc.cast.items():
                cast.setdefault(name, {"rig": c["rig"], "voice": c["voice"], "scenes": []})["scenes"].append(sc.id)
        return {
            "engine": __version__,
            "film": {"id": plan.id, "title": plan.title, "width": plan.width, "height": plan.height, "fps": plan.fps, "quality": plan.quality,
                     "canvas": list(plan.canvas), "transition": plan.transition, "transition_duration": plan.transition_duration,
                     "screenplay": str(plan.source) if plan.source else None},
            "output": film,
            "cast": cast,
            "scenes": [{"id": r.id, "composition": str(r.composition), "part": str(r.part), "duration": r.duration, "compile_key": r.compile_key,
                        "render_key": r.render_key, "part_key": r.part_key, "reused": r.reused, "speech": r.speech, "assets": r.assets,
                        "timings": {"duration": r.timings.get("duration"), "lines": r.timings.get("lines", [])}} for r in results],
            "versions": {"hyperframes_cli": self.s.hyperframes_version, "character_skill_build": self.prov.csb["commit"],
                         "kokoro_model": self.speech.model_id() if results else None, "python": sys.version.split()[0]},
            "provenance": {**self.prov.record(), "tts": self.speech.identity()},
            "release_qualified": self.prov.release_qualified,
            "cache_events": self.speech.store.events + self.renders.events + self.parts.events,
            "speech_stats": self.speech.stats,
            "offline": self.s.offline,
            "wall_seconds": round(wall, 1),
        }
