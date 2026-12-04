"""The production pipeline: screenplay -> speech -> compile -> render -> normalize -> assemble -> verify -> publish.

Keys (A2): full SHA-256 of each stage's effective inputs (stage version, upstream key, referenced asset bytes,
character-skill-build content fingerprint, browser/HyperFrames/Node/FFmpeg identities, TTS runtime; A5: the selected
mouth-cue backend, plus the Rhubarb runtime digest when Rhubarb is the one used).
Objects are validated before publication and re-validated on every hit; corrupt entries are quarantined.

Concurrency and publication (A3):
  * every stage takes a per-key process lock (locking.FileLock) and re-checks the cache under it, so two jobs
    needing the same object build it once; a job holds at most one stage lock at a time;
  * compositions are content-addressed (build/compositions/<key>), never shared by different inputs;
  * a film is built in a private candidate folder under the per-output lock, verified, and only then published
    as an immutable generation by an atomic CURRENT.json pointer (publish.py); failures go to failed/;
  * every child process is supervised (timeouts, process-tree cleanup on timeout/interrupt).

  speech     cache/speech/<key>.wav            compile    build/compositions/<key>/ (+ per-file digests)
  render     cache/renders/<key>.mp4           normalize  cache/parts/<key>.mp4
  film       cache/films/<key>.mp4  -> copied into outputs/<film>/generations/<id>/film.mp4

`force=True` reads no cache at any stage (speech included); it still publishes validated results.
"""
from __future__ import annotations

import copy
import math
import os
from fractions import Fraction
import shutil
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, assets, lipsync, publish, renderer, srt
from .cache import CacheStore, media_meta_unchanged, validate_media
from .config import AetherError, Settings
from .expect import scene_frames as _scene_frames
from .locking import FileLock
from .offline_audit import audit_composition
from .perf import Perf, available_mb
from .provenance import Provenance
from .screenplay import FilmPlan, ScenePlan
from .tts import SpeechEngine
from .util import ffprobe, portable, read_json, run, sha256_file, stable_hash, write_json

STAGE_VERSION = {"compile": 4, "render": 4, "normalize": 5, "film": 4}   # film 4: one frame-aligned transition schedule for video/audio/SRT
STAMP = ".aether-compile.json"
TIMEOUTS = {"compile": 900, "render": 3 * 3600, "ffmpeg": 3600}     # seconds, scaled by AETHER_TIMEOUT_SCALE


def scene_frames(duration, fps: int) -> int:
    """Frames HyperFrames renders for an authored scene duration (exact decimal arithmetic)."""
    return _scene_frames(Fraction(str(duration)), fps)


def normalize_cmd(raw: Path, info: dict, width: int, height: int, fps: int, out: Path) -> list:
    """FFmpeg command that scales/retimes a rendered scene to the film format, adding silence if it has no audio."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", raw]
    if not info["audio"]:
        # Silence of EXACTLY the video's length, counted in samples. NEW-A4-03: a '-t' rounded to milliseconds could cut
        # the last frame. NEW-A7-01: '-shortest' cut the silence at an AAC packet boundary (1024 samples), so the part's
        # audio was up to 21 ms shorter than its video and every later scene of the film played that much early.
        frames = info["video"].get("frames") or round(Fraction(str(info["duration"])) * fps)
        samples = frames * 48000 // fps if (frames * 48000) % fps == 0 else math.ceil(Fraction(frames * 48000, fps))
        pad = math.ceil(info["duration"] * 1000) / 1000 + 2 / fps
        cmd += ["-f", "lavfi", "-t", f"{pad:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        vf = f"scale={width}:{height}:flags=lanczos,fps={fps},format=yuv420p"
        return cmd + ["-map", "0:v", "-map", "1:a", "-vf", vf, "-af", f"atrim=end_sample={samples}", "-c:v", "libx264", "-crf", "18",
                      "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-f", "mp4", out]
    vf = f"scale={width}:{height}:flags=lanczos,fps={fps},format=yuv420p"
    return cmd + ["-map", "0:v", "-map", "0:a", "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                  "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", "-f", "mp4", out]


def renderer_phases(phases: list, t_end: float) -> dict:
    """Seconds per HyperFrames phase (from time-stamped `@hf-progress` codes) plus its settings lines (A7)."""
    marks = [p for p in phases if "code" in p]
    spans: dict = {}
    for a, b in zip(marks, marks[1:] + [{"t": t_end}]):
        spans[a["code"]] = round(spans.get(a["code"], 0.0) + b["t"] - a["t"], 3)
    workers = next((p["workers"] for p in phases if "workers" in p), None)
    return {"phase_s": spans, "notes": [p["note"] for p in phases if "note" in p], "workers": workers}


def compile_key(upstream: dict, snap: list, speech: list, deps: dict, lipsync_key: dict) -> str:
    """Content address of one compiled scene: the upstream scene, the BYTES of every referenced asset (A2 / AC-02),
    the speech WAVs, the compiler dependency identities and the lip-sync backend."""
    return stable_hash({"v": STAGE_VERSION["compile"], "engine": __version__, "scene": upstream,
                        "assets": [[a.field, a.sha256] for a in snap], "speech": [c["sha256"] for c in speech],
                        "deps": deps, "lipsync": lipsync_key})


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
    def __init__(self, settings: Settings, *, force: bool = False, dry_run: bool = False, mode: str = "strict", verify: bool = True):
        self.s = settings
        self.force = force
        self.dry_run = dry_run
        self.mode = mode
        self.verify = verify
        self.speech = SpeechEngine(settings, force=force)
        self.renders = CacheStore(settings.cache_dir, "renders", ".mp4")
        self.parts = CacheStore(settings.cache_dir, "parts", ".mp4")
        self.films = CacheStore(settings.cache_dir, "films", ".mp4")
        self.env = settings.env()
        self.prov: Provenance | None = None
        self.lipsync: lipsync.Selection | None = None
        self.locks = settings.cache_dir / "locks"
        self.perf = Perf()                  # A7 stage instrumentation (never changes outputs)

    def _lock(self, stage: str, key: str) -> FileLock:
        return FileLock(self.locks / f"{stage}-{key}.lock", what=f"{stage} {key[:10]}")

    # ------------------------------------------------------------------------------------------ #
    def produce(self, plan: FilmPlan, out_dir: Path | None = None) -> dict:
        try:
            return self._produce(plan, out_dir)
        finally:
            self.perf.flush_env()

    def _produce(self, plan: FilmPlan, out_dir: Path | None) -> dict:
        t0 = time.perf_counter()
        P = self.perf
        char_root = self.s.require_char_root()
        self.prov = Provenance(self.s, self.mode)
        with P.stage("provenance"):
            self.prov.check()
        with P.stage("lipsync_select"):
            self.lipsync = lipsync.select(plan.lipsync, lipsync.identify(self.s), self.mode)
        if self.lipsync.dev_problem:
            self.prov.problems.append(f"lipsync: {self.lipsync.dev_problem}")
        for p in self.prov.problems:
            log(f"  ! dev mode: {p}")
        out_dir = Path(out_dir or self.s.output_dir / plan.id)
        with P.stage("preflight"):
            self.preflight(plan)
        log(f"film {plan.id!r}: {len(plan.scenes)} scene(s) -> {out_dir}  [{plan.width}x{plan.height} @ {plan.fps} fps, quality {plan.quality}"
            f"{', OFFLINE' if self.s.offline else ''}{', DEV (not release-qualified)' if not self.prov.release_qualified else ''}]")
        ls = self.lipsync
        log(f"lip sync: {ls.selected}{' (phoneme-based)' if ls.phoneme else ''}"
            + (f" [requested {ls.requested}; fallback: {ls.fallback}]" if ls.fallback else f" [requested {ls.requested}]"))
        if self.dry_run:
            logs = self.s.build_dir / "dry-run-logs" / plan.id
            for sc in plan.scenes:
                log(f"[{sc.index + 1}/{len(plan.scenes)}] scene {sc.id}")
                self._compile(sc, plan, char_root, self._speech(sc), logs)
            log("dry run: speech and compositions are ready; nothing rendered or published")
            return {"dry_run": True, "scenes": [sc.id for sc in plan.scenes]}

        with publish.output_lock(out_dir, self.locks):
            gid, cand = publish.new_candidate(out_dir)
            logs = cand / "logs"
            try:
                results = []

                def prepare(sc):
                    with P.stage("speech", scene=sc.id, lines=len(sc.lines)) as rec:
                        speech = self._speech(sc)
                        rec.update(cached=sum(bool(c["cached"]) for c in speech), audio_s=round(sum(c["duration_s"] or 0 for c in speech), 3))
                    with P.stage("compile", scene=sc.id) as rec:
                        comp, timings, ckey, c_reused, snap = self._compile(sc, plan, char_root, speech, logs)
                        rec["cached"] = c_reused
                    return speech, comp, timings, ckey, c_reused, snap

                # A7: speech + compile of scene i+1 run on one helper thread while scene i renders (render is mostly
                # browser/GPU time with spare CPU). Each thread holds at most one stage lock and never waits for a lock
                # while holding one, so the A3 deadlock argument still holds. AETHER_PREPARE_AHEAD=0: strictly serial.
                ahead = os.environ.get("AETHER_PREPARE_AHEAD", "1") != "0"
                pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prepare") if ahead else None
                pending = pool.submit(prepare, plan.scenes[0]) if pool and plan.scenes else None
                try:
                    for i, sc in enumerate(plan.scenes):
                        log(f"[{sc.index + 1}/{len(plan.scenes)}] scene {sc.id}")
                        if pending is not None:
                            speech, comp, timings, ckey, c_reused, snap = pending.result()
                            pending = pool.submit(prepare, plan.scenes[i + 1]) if i + 1 < len(plan.scenes) else None
                        else:
                            speech, comp, timings, ckey, c_reused, snap = prepare(sc)
                        with P.stage("render", scene=sc.id, frames=scene_frames(timings.get("duration"), plan.fps), fps=plan.fps,
                                     quality=plan.quality, canvas=list(plan.canvas)) as rec:
                            rkey, raw, r_reused = self._render(comp, ckey, plan, bool(sc.lines), logs, rec, rec["frames"])
                            rec["cached"] = r_reused
                        with P.stage("normalize", scene=sc.id) as rec:
                            pkey, part, p_reused = self._normalize(raw, rkey, plan, logs)
                            rec.update(cached=p_reused, bytes=part.stat().st_size)
                        results.append(SceneResult(sc.id, comp, timings, ckey, rkey, pkey, part, ffprobe(part)["duration"], speech,
                                                   {"compile": c_reused, "render": r_reused, "normalize": p_reused}, snap))
                        with P.stage("evidence", scene=sc.id):
                            publish.copy_scene_evidence(comp, cand / "scenes" / sc.id, exclude={STAMP})
                finally:
                    if pool is not None:
                        pool.shutdown(wait=True, cancel_futures=True)   # a running compile finishes (or times out) first
                with P.stage("assemble", scenes=len(results)) as rec:
                    film = self._assemble(plan, results, cand, logs)
                    rec.update(cached=film["reused"], bytes=(cand / "film.mp4").stat().st_size, frames=film["expected_frames"],
                               duration_s=round(film["duration"], 3))
                write_json(cand / "library.json", {"characters": plan.library})
                if plan.source:
                    shutil.copy2(plan.source, cand / "screenplay.json")
                with P.stage("manifest"):
                    manifest = self._manifest(plan, results, film, gid, time.perf_counter() - t0)
                    write_json(cand / "manifest.json", portable(manifest, [(cand, ""), (self.s.root, "<project>"), (Path.home(), "~")]))
            except BaseException as exc:
                (cand / "error.txt").write_text("".join(traceback.format_exception(exc))[-20000:], encoding="utf-8")
                P.write(logs / "perf.json")
                publish.settle(out_dir, gid, cand, "failed")
                raise

            report = None
            if self.verify:
                from .verify import status_of, summary, verify_film

                with P.stage("verify"):
                    report = verify_film(cand, plan.library, perf=P)
                log("verification:\n" + summary(report))
            # Only a PASS is published. A FAIL goes to failed/; UNVERIFIED (a required check could not be measured,
            # e.g. no Chrome for the DOM probe) and --no-verify go to unverified/. Neither replaces CURRENT.json.
            state = "unverified" if report is None else {"PASS": "verified", "FAIL": "failed"}.get(status_of(report), "unverified")
            with P.stage("publish", state=state):
                P.write(logs / "perf.json")                 # written before the move: complete up to publication
                dest = publish.settle(out_dir, gid, cand, state, film["sha256"])
        manifest["published"] = {"state": state, "generation": dest.relative_to(out_dir).as_posix(), "dir": str(dest)}
        manifest["verification"] = report
        log(f"{'published' if state == 'verified' else state.upper() + ' (not published)'}: {dest / 'film.mp4'}  "
            f"({film['duration']:.1f} s, {time.perf_counter() - t0:.0f} s wall)")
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

    def _compile(self, sc: ScenePlan, plan: FilmPlan, char_root: Path, speech: list, logs: Path):
        upstream = copy.deepcopy(sc.upstream)
        turns = [t for e in upstream["script"] for t in (e["together"] if "together" in e else [e])]
        spoken = [t for t in turns if "say" in t and "audio" not in t]
        if len(spoken) != len(speech):
            raise AetherError(f"internal: {len(spoken)} spoken turns but {len(speech)} speech clips in scene {sc.id}")
        for turn, clip in zip(spoken, speech):
            turn["audio"] = clip["file"]
        base = plan.source.parent if plan.source else Path.cwd()
        snap = assets.snapshot(upstream, sc.index, base, [base, *self.s.asset_roots])
        from . import flat_camera
        native_input, flat_config = flat_camera.prepare(upstream)
        compile_inputs = self.prov.compile_inputs()
        if flat_config is not None:
            compile_inputs = dict(compile_inputs, studio_flat_camera=flat_camera.identity(flat_config))
        key = compile_key(upstream, snap, speech, compile_inputs, self.lipsync.key())
        comp = self.s.build_dir / "compositions" / key          # content-addressed: different inputs never share it
        if not self.force and self._composition_valid(comp, key):
            log(f"    compile cached ({key[:10]})")
            return comp, read_json(comp / "timings.json"), key, True, self._asset_records(snap)
        with self._lock("compile", key):
            if not self.force and self._composition_valid(comp, key):
                log(f"    compile cached ({key[:10]}, built by another job)")
                return comp, read_json(comp / "timings.json"), key, True, self._asset_records(snap)
            comp.parent.mkdir(parents=True, exist_ok=True)
            src, tmp_comp = _unique(comp, ".src"), _unique(comp, ".out")
            t = time.perf_counter()
            try:
                (src / "voice").mkdir(parents=True)
                for clip in speech:
                    shutil.copyfile(self.speech.store.path(clip["key"]), src / clip["file"])
                    if sha256_file(src / clip["file"]) != clip["sha256"]:
                        raise AetherError(f"speech object changed while staging: {clip['file']}")
                assets.write(snap, src)
                write_json(src / "scene.json", native_input)
                # The RESOLVED backend, never upstream "auto" (which switches when any rhubarb is on PATH); RHUBARB is the
                # verified executable when Rhubarb was selected and is removed otherwise (lipsync.Selection.env).
                proc = run([sys.executable, char_root / "tools" / "scene.py", src / "scene.json", "--force", "-o", tmp_comp,
                            "--cues", self.lipsync.selected], cwd=char_root, env=self.lipsync.env(self.env),
                           log=logs / f"{sc.id}.compile.log", what=f"scene.py ({sc.id})", timeout=TIMEOUTS["compile"])
                for line in proc.stdout.splitlines():
                    if line.startswith("  !"):
                        log(f"    upstream note:{line[1:]}")
                if flat_config is not None:
                    flat_camera.install(tmp_comp, flat_config)
                    flat_camera.verify_install(tmp_comp, flat_config, self.s.chrome())
                self._audit_composition(tmp_comp)
                files = {f.relative_to(tmp_comp).as_posix(): sha256_file(f) for f in sorted(tmp_comp.rglob("*")) if f.is_file()}
                if "index.html" not in files or "timings.json" not in files:
                    raise AetherError(f"scene.py ({sc.id}) produced no index.html/timings.json")
                self._check_cue_backend(tmp_comp, sc.id)
                write_json(tmp_comp / STAMP, {"key": key, "files": files})
                if comp.exists():
                    shutil.rmtree(comp)                  # invalid object for this key (we hold its lock)
                os.replace(tmp_comp, comp)
            finally:
                for d in (src, tmp_comp):
                    if d.exists():
                        shutil.rmtree(d, ignore_errors=True)
        timings = read_json(comp / "timings.json")
        log(f"    compile done {time.perf_counter() - t:.1f}s -> {timings.get('duration')} s, {len(timings.get('lines', []))} line(s)")
        return comp, timings, key, False, self._asset_records(snap)

    def _check_cue_backend(self, comp: Path, scene_id: str) -> None:
        """Every cue file must say it was made by the selected backend (never a silently different one)."""
        from .avvisual import read_cues

        for f in sorted(comp.glob("*.cues.js")):
            cues = read_cues(f)
            method = (cues or {}).get("metadata", {}).get("method") if isinstance(cues, dict) else None
            if method != self.lipsync.selected:
                raise AetherError(f"scene.py ({scene_id}): {f.name} was made by {method!r}, not the selected backend "
                                  f"{self.lipsync.selected!r}; nothing was cached")

    @staticmethod
    def _asset_records(snap) -> list:
        return [{"field": a.field, "fields": list(a.fields), "source": a.source, "sha256": a.sha256, "bytes": a.size, "name": a.name} for a in snap]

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

    def _audit_composition(self, comp: Path) -> None:
        """Network references in what the renderer will load (offline_audit). Offline: refuse. Online: the film is
        recorded as not release-qualified (its look could depend on a remote server)."""
        findings = audit_composition(comp)
        if not findings:
            return
        if self.s.offline:
            raise AetherError(f"offline mode: composition {comp.name[:12]} references network resources: {findings[:5]}")
        msg = f"composition {comp.name[:12]} references network resources: {findings[:5]}"
        log(f"    warning: {msg}")
        if msg not in self.prov.problems:
            self.prov.problems.append(msg)

    def _cached(self, store: CacheStore, key: str) -> bool:
        return not self.force and store.lookup(key, media_meta_unchanged) is not None

    def _render(self, comp: Path, ckey: str, plan: FilmPlan, need_audio: bool, logs: Path, rec: dict | None = None, frames: int = 0):
        key = stable_hash({"v": STAGE_VERSION["render"], "compile": ckey, "fps": plan.fps, "quality": plan.quality,
                           "canvas": list(plan.canvas), "gpu": renderer.gpu_mode(self.env), "deps": self.prov.render_inputs()})
        if self._cached(self.renders, key):
            log(f"    render cached ({key[:10]})")
            return key, self.renders.path(key), True
        with self._lock("render", key):
            if self._cached(self.renders, key):
                log(f"    render cached ({key[:10]}, built by another job)")
                return key, self.renders.path(key), True
            # Audit right before the renderer would load it: covers compositions reused from cache (A6).
            self._audit_composition(comp)
            self.renders.dir.mkdir(parents=True, exist_ok=True)
            tmp = _unique(self.renders.path(key), ".partial.mp4")
            # The renderer writes its own work files into the project folder: render a disposable copy so the
            # compiled composition stays byte-identical to its stamp.
            stage = _unique(comp, ".render")
            hfcache = _unique(comp, ".hfcache")
            t = time.perf_counter()
            log(f"    render  HyperFrames {self.s.hyperframes_version} ...")
            phases: list = []
            try:
                shutil.copytree(comp, stage, ignore=shutil.ignore_patterns(STAMP))
                # Pinned local runtime + provisioned browser + a private, disposable CLI cache (A6): no npx, no downloads.
                env = renderer.render_env(self.s, self.env, hfcache)
                avail = available_mb()
                workers = renderer.render_workers(frames, plan.canvas, avail, env.get("AETHER_RENDER_WORKERS"))
                if rec is not None:
                    rec.update(available_mb=None if avail is None else round(avail), workers_requested=workers)
                run([*renderer.command(self.s), "render", "--fps", str(plan.fps), "--quality", plan.quality,
                     *(["--workers", str(workers)] if workers else []), "-o", tmp, "."], cwd=stage, env=env, log=logs / f"{comp.name[:12]}.render.log",
                    what=f"HyperFrames render ({ckey[:10]})", tail=1200, timeout=TIMEOUTS["render"], phases=phases)
                meta = validate_media(tmp, need_audio=need_audio, fps=plan.fps)
                self.renders.publish(key, tmp, meta, {"compile": ckey})
            finally:
                if rec is not None:
                    rec["renderer"] = renderer_phases(phases, t_end=time.time())
                    rec["gpu_mode"] = renderer.gpu_mode(self.env)
                if tmp.exists():
                    tmp.unlink()
                shutil.rmtree(stage, ignore_errors=True)
                shutil.rmtree(hfcache, ignore_errors=True)
        log(f"    render  done {time.perf_counter() - t:.0f}s")
        return key, self.renders.path(key), False

    def _normalize(self, raw: Path, rkey: str, plan: FilmPlan, logs: Path):
        key = stable_hash({"v": STAGE_VERSION["normalize"], "render": rkey, "w": plan.width, "h": plan.height, "fps": plan.fps,
                           "ffmpeg": self.prov.ffmpeg_inputs()})
        if self._cached(self.parts, key):
            return key, self.parts.path(key), True
        with self._lock("normalize", key):
            if self._cached(self.parts, key):
                return key, self.parts.path(key), True
            self.parts.dir.mkdir(parents=True, exist_ok=True)
            tmp = _unique(self.parts.path(key), ".partial.mp4")
            cmd = normalize_cmd(raw, ffprobe(raw), plan.width, plan.height, plan.fps, tmp)
            try:
                run(cmd, env=self.env, log=logs / "ffmpeg.log", what="FFmpeg normalize", timeout=TIMEOUTS["ffmpeg"])
                meta = validate_media(tmp, need_audio=True, width=plan.width, height=plan.height, fps=plan.fps)
                self.parts.publish(key, tmp, meta, {"render": rkey})
            finally:
                if tmp.exists():
                    tmp.unlink()
        return key, self.parts.path(key), False

    # ------------------------------------------------------------------------------------------ #
    def _assemble(self, plan: FilmPlan, results: list[SceneResult], cand: Path, logs: Path) -> dict:
        film = cand / "film.mp4"
        # Match the independent A expectation: nearest frame, Python's exact
        # ties-to-even rounding. Keep authored seconds in the screenplay; record
        # the effective transition at the execution boundary. Audio uses the
        # nearest corresponding 48 kHz sample count below.
        blend_frames = round(Fraction(str(plan.transition_duration))*plan.fps) if plan.transition else 0
        blend = blend_frames / plan.fps
        if blend and len(results) > 1 and blend * 2 >= min(r.duration for r in results):
            raise AetherError(f"transition {blend}s is too long for the shortest scene")
        key = stable_hash({"v": STAGE_VERSION["film"], "parts": [r.part_key for r in results], "t": plan.transition, "d": blend,
                           "fps": plan.fps, "w": plan.width, "h": plan.height, "ffmpeg": self.prov.ffmpeg_inputs()})
        reused = self._cached(self.films, key)
        if not reused:
            with self._lock("film", key):
                reused = self._cached(self.films, key)
                if not reused:
                    self._assemble_into_store(plan, results, key, blend, logs)
        log(f"film    {'cached' if reused else 'assembled'} ({key[:10]})")
        rec = self.films.lookup(key, media_meta_unchanged)
        if rec is None:
            raise AetherError(f"film object {key[:10]} failed validation after assembly")
        shutil.copyfile(self.films.path(key), film)
        if sha256_file(film) != rec["sha256"]:
            raise AetherError("film object changed while copying into the candidate")

        entries, offsets, offset_frames = [], [], 0
        for r in results:
            start = offset_frames / plan.fps
            offsets.append(round(start, 3))
            for n, ln in enumerate(r.timings.get("lines", [])):
                who = r.speech[n]["who"] if n < len(r.speech) else None
                entries.append((start + float(ln["start"]), start + float(ln["end"]), str(ln["text"]), r.id, who))
            offset_frames += scene_frames(r.timings["duration"],plan.fps) - blend_frames
        srt_name = None
        if plan.subtitles:
            srt_name = "film.srt"                       # ordered by start: simultaneous lines stay in time order (NEW-A4-01)
            srt.write(cand / srt_name, [(b, e, text) for b, e, text, _, _ in entries])
        poster = None
        info = ffprobe(film)
        if plan.poster is not None and plan.poster >= info["duration"]:
            raise AetherError(f"poster: {plan.poster:g} s is not inside the {info['duration']:.2f} s film")
        if plan.poster is not None:
            poster = cand / "film.jpg"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{plan.poster:g}", "-i", film, "-frames:v", "1", "-q:v", "2", poster],
                log=logs / "ffmpeg.log", what="poster", timeout=TIMEOUTS["ffmpeg"])
        # Expectations from the AUTHORED timeline (compiler data-duration), never from rendered part lengths (AC-16).
        frames = [scene_frames(r.timings.get("duration"), plan.fps) for r in results]
        expected_frames = sum(frames) - blend_frames * max(0, len(results) - 1)
        return {"path": "film.mp4", "srt": srt_name, "poster": poster and "film.jpg", "duration": info["duration"], "probe": info,
                "sha256": sha256_file(film), "film_key": key, "reused": reused, "scene_offsets": offsets,
                "lines": [{"start": round(b, 3), "end": round(e, 3), "text": t, "scene": s, "who": w} for b, e, t, s, w in entries],
                "effective_transition_frames": blend_frames,
                "effective_transition_seconds": blend,
                "expected_frames": expected_frames, "expected_duration": round(expected_frames / plan.fps, 4)}

    def _assemble_into_store(self, plan: FilmPlan, results, key: str, blend: float, logs: Path) -> None:
        self.films.dir.mkdir(parents=True, exist_ok=True)
        tmp = _unique(self.films.path(key), ".partial.mp4")
        inputs = sum((["-i", r.part] for r in results), [])
        if len(results) == 1:
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", results[0].part, "-c", "copy", "-movflags", "+faststart", "-f", "mp4", tmp]
        else:
            if plan.transition and blend > 0:
                chain, v, a, offset_frames = [], "[0:v]", "[0:a]", 0
                blend_frames=round(Fraction(str(blend))*plan.fps)
                blend_samples=round(Fraction(blend_frames*48000,plan.fps))
                for i in range(1, len(results)):
                    offset_frames += scene_frames(results[i-1].timings["duration"],plan.fps)-blend_frames
                    offset=offset_frames/plan.fps
                    chain.append(f"{v}[{i}:v]xfade=transition={plan.transition}:duration={blend:.9f}:offset={offset:.9f}[v{i}]")
                    chain.append(f"{a}[{i}:a]acrossfade=ns={blend_samples}[a{i}]")
                    v, a = f"[v{i}]", f"[a{i}]"
                cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(chain), "-map", v, "-map", a]
            else:
                chain = "".join(f"[{i}:v][{i}:a]" for i in range(len(results))) + f"concat=n={len(results)}:v=1:a=1[v][a]"
                cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", chain, "-map", "[v]", "-map", "[a]"]
            cmd += ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(plan.fps), "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", "-f", "mp4", tmp]
        log("film    assembling with FFmpeg ...")
        try:
            run(cmd, env=self.env, log=logs / "ffmpeg.log", what="FFmpeg assemble", timeout=TIMEOUTS["ffmpeg"])
            meta = validate_media(tmp, need_audio=True, width=plan.width, height=plan.height, fps=plan.fps)
            self.films.publish(key, tmp, meta, {"parts": [r.part_key for r in results]})
        finally:
            if tmp.exists():
                tmp.unlink()

    def _manifest(self, plan: FilmPlan, results, film: dict, gid: str, wall: float) -> dict:
        """Portable (AC-17): paths are relative to the generation folder; caches are referenced by key."""
        from .foundry import pin_record

        cast = {}
        for sc in plan.scenes:
            for name, c in sc.cast.items():
                cast.setdefault(name, {"rig": c["rig"], "voice": c["voice"], "scenes": []})["scenes"].append(sc.id)
        appearances = {sc.id: {name: pin_record(pin) for name, pin in sc.appearances.items()}
                       for sc in plan.scenes if sc.appearances}
        return {
            "schema": 4,
            "engine": __version__,
            "generation": gid,
            "film": {"id": plan.id, "title": plan.title, "width": plan.width, "height": plan.height, "fps": plan.fps, "quality": plan.quality,
                     "canvas": list(plan.canvas), "transition": plan.transition, "transition_duration": plan.transition_duration,
                     "screenplay": "screenplay.json" if plan.source else None, "library": "library.json", "overrides": plan.overrides},
            "output": film,
            "cast": cast,
            **({"appearance_pins": appearances} if appearances else {}),
            "lipsync": self.lipsync.record(),
            "scenes": [{"id": r.id, "evidence": f"scenes/{r.id}", "duration": r.duration, "authored_duration": r.timings.get("duration"),
                        "expected_frames": scene_frames(r.timings.get("duration"), plan.fps), "compile_key": r.compile_key,
                        "render_key": r.render_key, "part_key": r.part_key, "reused": r.reused, "speech": r.speech, "assets": r.assets,
                        "timings": {"duration": r.timings.get("duration"), "lines": r.timings.get("lines", [])}} for r in results],
            "versions": {"hyperframes_cli": self.s.hyperframes_version, "character_skill_build": self.prov.csb["commit"],
                         "kokoro_model": self.speech.model_id() if results else None, "python": sys.version.split()[0]},
            "provenance": {**self.prov.record(), "tts": self.speech.identity()},
            "release_qualified": self.prov.release_qualified,
            "cache_events": self.speech.store.events + self.renders.events + self.parts.events + self.films.events,
            "speech_stats": self.speech.stats,
            "offline": self.s.offline,
            "wall_seconds": round(wall, 1),
        }
