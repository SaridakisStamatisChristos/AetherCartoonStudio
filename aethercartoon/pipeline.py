"""The production pipeline: screenplay -> speech -> compile -> render -> normalize -> assemble -> verify.

Every stage is keyed by a content hash of its inputs, so a rerun only redoes what changed and an
interrupted run resumes at the first unfinished stage:

  speech     cache/speech/<key>.wav            key: text, voice, speed, lang, model hashes
  compile    build/<film>/<scene>/composition  key: upstream scene.json (incl. speech keys), character-skill-build commit
  render     cache/renders/<key>.mp4           key: compile key, fps, quality, HyperFrames CLI version
  normalize  cache/parts/<key>.mp4             key: render key, output width/height/fps
  film       outputs/<film>/film.mp4 (+ .srt, .jpg, manifest.json, verify.json)

Renders and parts are written to a temporary name and renamed when complete; a crash never leaves a
half-written file that a later run would trust.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .config import AetherError, Settings
from .screenplay import FilmPlan, ScenePlan
from .tts import SpeechEngine
from .util import ffprobe, link_or_copy, media_ok, read_json, run, srt_stamp, stable_hash, write_json


def log(msg: str) -> None:
    print(msg, flush=True)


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


class Producer:
    def __init__(self, settings: Settings, *, force: bool = False, dry_run: bool = False):
        self.s = settings
        self.force = force
        self.dry_run = dry_run
        self.speech = SpeechEngine(settings)
        self.env = settings.env()

    # ------------------------------------------------------------------------------------------ #
    def produce(self, plan: FilmPlan, out_dir: Path | None = None) -> dict:
        t0 = time.perf_counter()
        char_root = self.s.require_char_root()
        commit = self.s.char_commit() or "unknown"
        if commit != self.s.char_commit_pinned:
            log(f"  ! character-skill-build is at {commit[:12]}, lock pins {self.s.char_commit_pinned[:12]} (renders are keyed by the actual commit)")
        out_dir = Path(out_dir or self.s.output_dir / plan.id)
        build_root = self.s.build_dir / plan.id
        self.preflight(plan)
        logs = out_dir / "logs"
        log(f"film {plan.id!r}: {len(plan.scenes)} scene(s) -> {out_dir}  [{plan.width}x{plan.height} @ {plan.fps} fps, quality {plan.quality}{', OFFLINE' if self.s.offline else ''}]")

        results = []
        for sc in plan.scenes:
            log(f"[{sc.index + 1}/{len(plan.scenes)}] scene {sc.id}")
            speech = self._speech(sc)
            comp_dir, timings, ckey, c_reused = self._compile(sc, plan, build_root / sc.id, char_root, commit, logs)
            if self.dry_run:
                results.append(SceneResult(sc.id, comp_dir, timings, ckey, "", "", Path(), timings.get("duration", 0), speech, {"compile": c_reused}))
                continue
            rkey, raw, r_reused = self._render(comp_dir, ckey, plan, logs)
            pkey, part, p_reused = self._normalize(raw, rkey, plan, logs)
            dur = ffprobe(part)["duration"]
            results.append(SceneResult(sc.id, comp_dir, timings, ckey, rkey, pkey, part, dur, speech, {"compile": c_reused, "render": r_reused, "normalize": p_reused}))
        if self.dry_run:
            log("dry run: speech and compositions are ready; nothing rendered")
            return {"dry_run": True, "scenes": [r.id for r in results]}

        film = self._assemble(plan, results, out_dir, logs)
        manifest = self._manifest(plan, results, film, commit, time.perf_counter() - t0)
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
            line.turn["audio"] = f"voice/{line.who}-{clip.key}.wav"
            clips.append({"who": line.who, "voice": clip.voice, "key": clip.key, "file": line.turn["audio"], "duration_s": clip.duration,
                          "cached": clip.cached, "text": line.text, "rms_dbfs": clip.meta.get("rms_dbfs")})
            log(f"    speech {'cached' if clip.cached else 'new   '} {line.who:<9} {clip.voice:<10} {clip.duration:5.2f}s  {line.text[:60]}")
        return clips

    def _compile(self, sc: ScenePlan, plan: FilmPlan, work: Path, char_root: Path, commit: str, logs: Path):
        src, comp = work / "src", work / "composition"
        key = stable_hash({"scene": sc.upstream, "char_commit": commit, "engine": __version__})[:20]
        stamp = comp / ".aether-compile.json"
        if not self.force and stamp.is_file() and read_json(stamp).get("key") == key and (comp / "timings.json").is_file():
            log(f"    compile cached ({key[:10]})")
            return comp, read_json(comp / "timings.json"), key, True
        if src.exists():
            shutil.rmtree(src)
        (src / "voice").mkdir(parents=True)
        for line in sc.lines:
            name = Path(line.turn["audio"]).name
            link_or_copy(self.s.cache_dir / "speech" / name.rsplit("-", 1)[1], src / "voice" / name)
        write_json(src / "scene.json", sc.upstream)
        if comp.exists():
            shutil.rmtree(comp)          # engine-owned build folder (never a user file)
        t = time.perf_counter()
        proc = run([sys.executable, char_root / "tools" / "scene.py", src / "scene.json", "--force", "-o", comp],
                   cwd=char_root, env=self.env, log=logs / f"{sc.id}.compile.log", what=f"scene.py ({sc.id})")
        for line in proc.stdout.splitlines():
            if line.startswith("  !"):
                log(f"    upstream note:{line[1:]}")
        timings = read_json(comp / "timings.json")
        if self.s.offline:
            self._audit_offline(comp)
        write_json(stamp, {"key": key, "char_commit": commit})
        log(f"    compile done {time.perf_counter() - t:.1f}s -> {timings.get('duration')} s, {len(timings.get('lines', []))} line(s)")
        return comp, timings, key, False

    def _audit_offline(self, comp: Path) -> None:
        import re

        html = (comp / "index.html").read_text(encoding="utf-8")
        ext = sorted(set(re.findall(r"""(?:src|href)\s*=\s*["'](https?://[^"']+)""", html)))
        if ext:
            raise AetherError(f"offline mode: {comp / 'index.html'} references network assets: {ext[:5]}")

    def _render(self, comp: Path, ckey: str, plan: FilmPlan, logs: Path):
        key = stable_hash({"compile": ckey, "fps": plan.fps, "quality": plan.quality, "hf": self.s.hyperframes_version, "canvas": plan.canvas})[:20]
        dst = self.s.cache_dir / "renders" / f"{key}.mp4"
        if not self.force and media_ok(dst):
            log(f"    render cached ({key[:10]})")
            return key, dst, True
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f"{key}.partial.mp4")
        for stale in dst.parent.glob(f"*{key}.partial*"):          # leftovers of an interrupted render (ours or HyperFrames')
            shutil.rmtree(stale, ignore_errors=True) if stale.is_dir() else stale.unlink(missing_ok=True)
        t = time.perf_counter()
        log(f"    render  HyperFrames {self.s.hyperframes_version} ...")
        run([self.s.npx(), "--yes", f"hyperframes@{self.s.hyperframes_version}", "render", "--fps", str(plan.fps), "--quality", plan.quality, "-o", tmp, "."],
            cwd=comp, env=self.env, log=logs / f"{comp.parent.name}.render.log", what=f"HyperFrames render ({comp.parent.name})", tail=1200)
        if not media_ok(tmp):
            raise AetherError(f"render produced no readable video: {tmp}")
        os.replace(tmp, dst)
        log(f"    render  done {time.perf_counter() - t:.0f}s")
        return key, dst, False

    def _normalize(self, raw: Path, rkey: str, plan: FilmPlan, logs: Path):
        key = stable_hash({"render": rkey, "w": plan.width, "h": plan.height, "fps": plan.fps, "v": 1})[:20]
        dst = self.s.cache_dir / "parts" / f"{key}.mp4"
        if not self.force and media_ok(dst):
            return key, dst, True
        dst.parent.mkdir(parents=True, exist_ok=True)
        info = ffprobe(raw)
        tmp = dst.with_name(f"{key}.partial.mp4")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", raw]
        if not info["audio"]:
            cmd += ["-f", "lavfi", "-t", f"{info['duration']:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        vf = f"scale={plan.width}:{plan.height}:flags=lanczos,fps={plan.fps},format=yuv420p"
        cmd += ["-map", "0:v", "-map", "0:a" if info["audio"] else "1:a", "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", tmp]
        run(cmd, env=self.env, log=logs / "ffmpeg.log", what="FFmpeg normalize")
        os.replace(tmp, dst)
        return key, dst, False

    # ------------------------------------------------------------------------------------------ #
    def _assemble(self, plan: FilmPlan, results: list[SceneResult], out_dir: Path, logs: Path) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        film = out_dir / "film.mp4"
        blend = plan.transition_duration if plan.transition else 0.0
        if blend and len(results) > 1 and blend * 2 >= min(r.duration for r in results):
            raise AetherError(f"transition {blend}s is too long for the shortest scene")
        key = stable_hash({"parts": [r.part_key for r in results], "t": plan.transition, "d": blend})[:20]
        stamp = out_dir / ".aether-film.json"
        tmp = out_dir / "film.partial.mp4"
        if not self.force and media_ok(film) and stamp.is_file() and read_json(stamp).get("key") == key:
            log("film    cached")
        else:
            inputs = sum((["-i", r.part] for r in results), [])
            if len(results) == 1:
                cmd = ["ffmpeg", "-y", "-v", "error", "-i", results[0].part, "-c", "copy", "-movflags", "+faststart", tmp]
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
                cmd += ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(plan.fps), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp]
            log("film    assembling with FFmpeg ...")
            run(cmd, env=self.env, log=logs / "ffmpeg.log", what="FFmpeg assemble")
            os.replace(tmp, film)
            write_json(stamp, {"key": key})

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
        if plan.poster is not None and plan.poster >= ffprobe(film)["duration"]:
            raise AetherError(f"poster: {plan.poster:g} s is not inside the {ffprobe(film)['duration']:.2f} s film")
        if plan.poster is not None:
            poster = out_dir / "film.jpg"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{plan.poster:g}", "-i", film, "-frames:v", "1", "-q:v", "2", poster], log=logs / "ffmpeg.log", what="poster")
        info = ffprobe(film)
        return {"path": str(film), "srt": srt and str(srt), "poster": poster and str(poster), "duration": info["duration"], "probe": info,
                "scene_offsets": offsets, "lines": [{"start": round(b, 3), "end": round(e, 3), "text": t, "scene": s} for b, e, t, s in entries],
                "expected_duration": round(sum(r.duration for r in results) - blend * (len(results) - 1), 3)}

    def _manifest(self, plan: FilmPlan, results, film: dict, commit: str, wall: float) -> dict:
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
                        "render_key": r.render_key, "part_key": r.part_key, "reused": r.reused, "speech": r.speech,
                        "timings": {"duration": r.timings.get("duration"), "lines": r.timings.get("lines", [])}} for r in results],
            "versions": {"hyperframes_cli": self.s.hyperframes_version, "character_skill_build": commit, "kokoro_model": self.speech.model_id() if results else None,
                         "python": sys.version.split()[0]},
            "speech_stats": self.speech.stats,
            "offline": self.s.offline,
            "wall_seconds": round(wall, 1),
        }
