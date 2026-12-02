"""Acceptance checks for a produced film generation (A4: independent audiovisual acceptance).

Every check reports a status: PASS, FAIL, UNVERIFIED (could not be measured: missing evidence/tool, too small)
or NOT_APPLICABLE (the film has nothing the check applies to: no dialogue, narrator only, static shot, ...),
plus its scope and numbers. The film is PASS only if no check FAILs and no required check is UNVERIFIED;
only a PASS generation is published as verified (pipeline.py).

Expectations come from expect.py (screenplay + compiled composition + source WAVs), never from the rendered parts.

  decode      FFmpeg decodes every video frame and the audio stream without error
  format      resolution, header frame rate and an audio stream as requested
  frames      decoded frame count = expected (exact frame arithmetic), timestamps strictly uniform at 1/fps
              (measured independently of the header r_frame_rate); longest identical-frame run reported
  duration    container and audio durations match the expected frame count (audio within AUDIO_TOL_S)
  timeline    plan vs compiled schedule vs WAVs: line count/text/speaker/voice, speech-key binding, audio clip
              starts and lengths, scene durations (expect.py)
  dialogue    each line's source recording is in the film at its time (avaudio.py: NCC, lag, gain, audibility)
  audio_mix   nothing else is in the film audio (residual after the expected dialogue + sound-effect mix; expected silence)
  subtitles   SRT: count, numbering, order, text, start AND end within 1.5 ms, bounds (srt.py)
  sidecars    optional files exist exactly when this production made them
  cues        mouth cue files: structure (contiguous, finite, known shapes, bounds, closes), bound to the line's
              WAV and text, open shapes on voiced audio; no stale/unused cue files
  mouth       rendered mouth ROI follows the rig's mouth channel during each visible spoken line (avvisual.py)
  motion      rendered characters move where the composition moves them; static shots N/A (avvisual.py)
  continuity  DOM rig identity per cast member and scene, one runtime bundle (avvisual.py)
  captions    burned-in captions: DOM caption state at line midpoints (pixel legibility not measured)
  sfx         A8 per-action sound effects: each clip plays a declared sound's bytes at its volume, exactly when the
              runtime's action steps say, and is in the film at that time and level (avsfx.py); N/A without sounds

Also writes continuity.png (a frame from each scene, side by side) for human review.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

from .config import ROOT, AetherError
from .util import ffprobe, portable, read_json, write_json

AUDIO_TOL_S = 0.05            # AAC frame (21.3 ms at 48 kHz) + encoder priming/padding, measured <= 16 ms
CUE_LEN_TOL = 0.0101
CUE_PHI_MIN = 0.45            # calibrated: positives 0.55-0.85 (A4 evidence); time-shifted cues <= 0.50 at 0.3 s
CUE_PHI_MARGIN = 0.05         # a displacement beyond +-CUE_PEAK_LAG_S must fit clearly better (plateaus on short lines tie)
CUE_PEAK_LAG_S = 0.15         # calibration films peak within +-0.08 s; a-day-out (holdout) 0.12 s -> raised; 0.3 s delay negative
SHAPES = set("ABCDEFGHX")
OPEN = set("BCDEFGH")
CLOSED = set("XA")
# A5: closed-lip A (M, B, P) is neither "voiced" nor "silent" (m and b are voiced with the lips shut), so it is left out
# of the cue/audio phi. Labelled evidence (A5 evidence, 28 clips x 4 backends, thresholds unchanged): Rhubarb positives
# 24/28 -> 28/28, negatives passing not increased. Definition change only; CUE_PHI_MIN / MARGIN / PEAK_LAG unchanged.
CUE_NEUTRAL = frozenset("A")
REQUIRED = ("decode", "format", "frames", "duration", "timeline", "dialogue", "audio_mix", "subtitles", "sidecars", "cues",
            "mouth", "motion", "continuity", "captions", "sfx")


def _st(status: str, **info) -> dict:
    return {"status": status, "pass": status in ("PASS", "NOT_APPLICABLE"), **info}


def _framemd5(film: Path) -> tuple[list[tuple[int, str]], int | None, str | None]:
    """Decoded video frames as (pts, md5) with the stream time base denominator; error text on decode failure."""
    proc = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(film), "-map", "0:v:0", "-f", "framemd5", "-"],
                          capture_output=True, text=True)
    frames, tb = [], None
    for line in proc.stdout.splitlines():
        if line.startswith("#tb 0:"):
            tb = int(line.split("/")[-1])
        elif line and not line.startswith("#"):
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 6 and parts[0] == "0":
                frames.append((int(parts[1]), parts[5]))
    return frames, tb, (proc.stderr.strip()[-300:] or f"exit {proc.returncode}") if proc.returncode else None


def _audio_decode_error(film: Path) -> str | None:
    proc = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(film), "-map", "0:a:0", "-f", "null", "-"], capture_output=True, text=True)
    return (proc.stderr.strip()[-300:] or f"exit {proc.returncode}") if proc.returncode else None


def _check_frames(frames, tb, exp) -> dict:
    n = len(frames)
    pts = sorted(p for p, _ in frames)
    deltas = sorted({b - a for a, b in zip(pts, pts[1:])})
    want_delta = tb / exp.fps if tb else None
    problems = []
    tol = 0 if exp.blend_exact else 1
    if abs(n - exp.frames) > tol:
        problems.append(f"{n} decoded frames, expected {exp.frames} ({exp.frames / exp.fps:.3f} s at {exp.fps} fps)")
    if len(set(pts)) != n:
        problems.append("duplicate frame timestamps")
    measured = None
    if len(deltas) == 1 and tb:
        measured = tb / deltas[0]
        if want_delta is None or abs(deltas[0] - want_delta) > 1e-9:
            problems.append(f"frame interval {deltas[0]}/{tb} s, expected 1/{exp.fps} s")
    elif n > 1:
        problems.append(f"non-uniform frame intervals {deltas[:5]} (time base 1/{tb})")
    if pts and pts[0] != 0:
        problems.append(f"first frame at pts {pts[0]}, expected 0")
    longest, run, prev = 0, 0, None
    for _, h in sorted(frames):
        run = run + 1 if h == prev else 1
        longest, prev = max(longest, run), h
    return _st("FAIL" if problems else "PASS", decoded=n, expected=exp.frames, tolerance_frames=tol,
               measured_fps=None if measured is None else round(measured, 4), longest_identical_run_s=round(longest / exp.fps, 3), problems=problems)


def _voiced_mask(pcm, sr: int, hop: float = 0.01):
    import numpy as np

    h = int(sr * hop)
    if pcm.size < h:
        return np.zeros(0, bool)
    frames = pcm[: pcm.size // h * h].reshape(-1, h)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    peak = float(rms.max()) if rms.size else 0.0
    thr = max(peak * 10 ** (-30 / 20), 10 ** (-50 / 20))
    return rms > thr


def cue_audio_agreement(pcm, sr: int, mouth_cues: list, hop: float = 0.01, neutral: frozenset = frozenset()) -> dict:
    """Phi (Matthews) correlation of 'voiced' (10 ms RMS within 30 dB of the line's peak) and 'open shape', at lag 0,
    and the cue delay in +-0.5 s where it peaks (peak_lag_s > 0: the cues run late). A coarse envelope test: it rejects cues displaced in time or made from
    unrelated audio of a different rhythm, but cannot tell two short utterances with similar envelopes apart.
    `neutral`: shapes that predict neither voiced nor unvoiced audio; frames under them are left out of the correlation."""
    import numpy as np

    voiced = _voiced_mask(pcm, sr, hop)
    starts = np.array([c["start"] for c in mouth_cues])
    ends = np.array([c["end"] for c in mouth_cues])
    is_open = np.array([c["value"] in OPEN for c in mouth_cues])
    is_neutral = np.array([c["value"] in neutral for c in mouth_cues])

    def open_at(delay: float):
        """(open-shape mask, counted-frame mask) if the cues were `delay` seconds late relative to the audio
        (cue time = audio time + delay)."""
        t = (np.arange(voiced.size) + 0.5) * hop + delay
        k = np.searchsorted(starts, t, side="right") - 1
        ok = (k >= 0) & (t < ends[np.clip(k, 0, len(ends) - 1)])
        kk = np.clip(k, 0, len(is_open) - 1)
        return np.where(ok, is_open[kk], False), ~(ok & is_neutral[kk])

    def phi(m):
        b, keep = m
        a = voiced[keep].astype(float)
        b = b[keep].astype(float)
        return 0.0 if a.size < 2 or a.std() == 0 or b.std() == 0 else float(np.corrcoef(a, b)[0, 1])

    lags = np.round(np.arange(-0.5, 0.5001, 0.02), 2)
    scan = np.array([phi(open_at(s)) for s in lags])
    best = float(scan.max())
    k = min((i for i in range(lags.size) if scan[i] >= best - 1e-9), key=lambda i: abs(lags[i]))   # ties: nearest to 0
    farm = np.abs(lags) > CUE_PEAK_LAG_S + 1e-9
    far = scan[farm]
    far_lag = float(lags[farm][int(np.argmax(far))]) if far.size else None
    return {"phi": round(phi(open_at(0.0)), 3), "peak_lag_s": float(lags[k]), "peak_phi": round(best, 3),
            "best_far_phi": round(float(far.max()), 3) if far.size else None, "best_far_lag_s": far_lag}


def _cue_items_ok(mc) -> bool:
    return bool(mc) and all(isinstance(c, dict) and all(isinstance(c.get(k), (int, float)) and not isinstance(c.get(k), bool)
                                                       and math.isfinite(c[k]) for k in ("start", "end")) and c.get("value") in SHAPES for c in mc)


def cue_structure_problems(md: dict, mc: list, length: float | None) -> list[str]:
    """A4 structural rules for one line's mouth cues (used by the cues check and by the A5 measurement)."""
    if not _cue_items_ok(mc):
        return ["empty cue list or a cue with a non-finite time / unknown shape"]
    problems = []
    if abs(mc[0]["start"]) > 1e-6:
        problems.append(f"first cue starts at {mc[0]['start']}")
    for a, b in zip(mc, mc[1:]):
        if abs(a["end"] - b["start"]) > 1e-6:
            problems.append(f"gap/overlap between cues at {a['end']}")
            break
    if any(c["end"] <= c["start"] for c in mc):
        problems.append("a cue has end <= start")
    if mc[-1]["value"] not in CLOSED:
        problems.append(f"line ends on open shape {mc[-1]['value']!r}")
    dur = md.get("duration")
    if length is not None and (not isinstance(dur, (int, float)) or abs(dur - length) > CUE_LEN_TOL or abs(mc[-1]["end"] - length) > CUE_LEN_TOL):
        problems.append(f"cue length {mc[-1]['end']} / metadata {dur} != WAV length {length:.3f}")
    return problems


def _lipsync_expectation(exp) -> tuple[str | None, list[str], dict | None]:
    """(expected cue `method`, problems, backend summary) from the manifest's lipsync record (schema >= 4, A5).
    Pre-A5 generations (schema 3) recorded no backend: the label is then not checked (reported as such)."""
    from .screenplay import LIPSYNC_BACKENDS

    if getattr(exp, "schema", 3) < 4:
        return None, [], {"recorded": False, "note": "generation predates A5: backend not recorded, cue labels not checked"}
    rec = exp.lipsync_record
    if not isinstance(rec, dict) or rec.get("requested") not in LIPSYNC_BACKENDS or rec.get("selected") not in LIPSYNC_BACKENDS[1:]:
        return None, ["manifest has no valid lipsync record (requested/selected backend)"], None
    req, sel, problems = rec["requested"], rec["selected"], []
    if req != exp.lipsync_requested:
        problems.append(f"manifest says lipsync {req!r} was requested; the screenplay with recorded overrides gives {exp.lipsync_requested!r}")
    if req != "auto" and sel != req:
        problems.append(f"backend {req!r} was requested but {sel!r} was used")
    if rec.get("phoneme_based") is not (sel == "rhubarb"):
        problems.append(f"phoneme_based={rec.get('phoneme_based')!r} is wrong for backend {sel!r}")
    if req == "auto" and sel != "rhubarb" and not rec.get("fallback"):
        problems.append("auto fell back from Rhubarb without a recorded reason")
    rh = rec.get("rhubarb") if isinstance(rec.get("rhubarb"), dict) else {}
    if sel == "rhubarb" and not (rh.get("runtime_sha256") and rh.get("version")):
        problems.append("Rhubarb was used but its version/runtime digest is not recorded")
    return sel, problems, {"recorded": True, "requested": req, "selected": sel, "phoneme_based": sel == "rhubarb",
                           "fallback": rec.get("fallback"), "rhubarb_version": rh.get("version"), "rhubarb_pinned": rh.get("pinned")}


def _check_cues(exp, clips) -> dict:
    from .avvisual import read_cues

    lines, problems_all = [], []
    want_method, backend_problems, backend = _lipsync_expectation(exp)
    problems_all += backend_problems
    for sc in exp.scenes:
        expected_files = set()
        for ln in sc.lines:
            base = {"scene": sc.id, "who": ln.who, "text": ln.text[:50]}
            if not ln.clip_src:
                lines.append({**base, "status": "UNVERIFIED", "reason": "no speech clip"})
                continue
            name = f"{Path(ln.clip_src).stem.replace('-', '_')}.cues.js"
            expected_files.add(name)
            path = sc.evidence / name
            if not path.is_file():
                lines.append({**base, "status": "NOT_APPLICABLE" if ln.narrator else "FAIL",
                              **({"reason": "narrator: no mouth cues"} if ln.narrator else {"problems": ["no cue file"]})})
                continue
            cues, problems = read_cues(path), []
            if not isinstance(cues, dict) or not isinstance(cues.get("mouthCues"), list) or not isinstance(cues.get("metadata"), dict):
                lines.append({**base, "status": "FAIL", "problems": ["cue file is not a {metadata, mouthCues} object"]})
                continue
            md, mc = cues["metadata"], cues["mouthCues"]
            length = (ln.wav_samples / ln.wav_rate) if ln.wav_samples else None
            if md.get("soundFile") != ln.clip_src:
                problems.append(f"cues were made from {md.get('soundFile')!r}, not {ln.clip_src!r}")
            if md.get("text") is not None and str(md["text"]).strip() != ln.text:
                problems.append("cue text differs from the line")
            if want_method is not None and md.get("method") != want_method:
                problems.append(f"cues are labelled {md.get('method')!r}, but this production used the {want_method!r} backend")
            ok_items = _cue_items_ok(mc)
            problems += cue_structure_problems(md, mc, length)
            agreement = None
            pcm = clips.get(ln.clip_src)
            if pcm is not None and mc and ok_items:
                from .avaudio import SR

                agreement = cue_audio_agreement(pcm, SR, mc, neutral=CUE_NEUTRAL)
                if agreement["phi"] < CUE_PHI_MIN:
                    problems.append(f"open shapes do not follow the voiced audio (phi {agreement['phi']:.2f} < {CUE_PHI_MIN})")
                if agreement["best_far_phi"] is not None and agreement["best_far_phi"] > agreement["phi"] + CUE_PHI_MARGIN:
                    problems.append(f"cues fit the audio better displaced by {agreement['best_far_lag_s']:+.2f} s (phi {agreement['best_far_phi']:.2f} "
                                    f"vs {agreement['phi']:.2f} in place, beyond +-{CUE_PEAK_LAG_S} s)")
            lines.append({**base, "status": "FAIL" if problems else "PASS", "shapes": len(mc), "method": md.get("method"),
                          "audio_agreement": agreement, "problems": problems})
        stray = sorted(f.name for f in sc.evidence.glob("*.cues.js") if f.name not in expected_files)
        if stray:
            problems_all.append(f"{sc.id}: cue files not belonging to any line: {stray}")
    st = [x["status"] for x in lines]
    if not lines and not problems_all:
        return _st("NOT_APPLICABLE", reason="no spoken lines", lines=[], backend=backend)
    status = "FAIL" if ("FAIL" in st or problems_all) else ("UNVERIFIED" if "UNVERIFIED" in st else ("PASS" if "PASS" in st else "NOT_APPLICABLE"))
    return _st(status, lines=lines, problems=problems_all, backend=backend,
               scope="structure + binding to the line's WAV/text + open shapes on voiced audio + backend label vs the production record "
                     "(not phoneme accuracy)")


def verify_film(out_dir: Path, library: dict | None = None, sheet: bool = True, write: bool = True, perf=None) -> dict:
    """write=False: read-only re-verification (a published generation is never modified).
    perf: an optional perf.Perf that receives sub-stage timings (A7); it never changes the report."""
    from .perf import NULL
    from .publish import resolve

    P = perf or NULL

    out_dir = resolve(Path(out_dir))
    try:
        mf = read_json(out_dir / "manifest.json")
        film = out_dir / mf["output"]["path"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AetherError(f"{out_dir / 'manifest.json'}: unreadable or incomplete manifest ({type(exc).__name__}); cannot verify") from None
    if not film.is_file():
        raise AetherError(f"{film}: the film named by the manifest is missing; cannot verify")
    checks: dict[str, dict] = {}
    limitations: list[str] = []

    # A7 speed: the independent slow parts run concurrently -- the full video decode (FFmpeg framemd5), the per-scene
    # DOM probes (one headless Chrome each, own temporary profile) and the contact sheet run in worker threads while the
    # audio checks run here. Results are collected in scene order, so the report is the same as a serial run.
    with ThreadPoolExecutor(max_workers=1 + PROBE_JOBS, thread_name_prefix="verify") as pool:
        return _verify(out_dir, mf, film, checks, limitations, pool, P, sheet, write)


PROBE_JOBS = 3          # concurrent DOM-probe browsers (each ~0.3-0.5 GB, mostly waiting on page seeks)


def _staged(P, name, fn, *args, **attrs):
    def run():
        with P.stage(name, **attrs) as rec:
            return fn(rec, *args)
    return run


def _decode_video(rec, film):
    out = _framemd5(film)
    rec["frames"] = len(out[0])
    return out


def _probe_one(rec, probe, sc, times, chrome):
    try:
        return probe.probe_composition(sc.evidence, times, chrome=chrome, pose=True), None
    except probe.ProbeError as e:
        return None, str(e)


def _verify(out_dir, mf, film, checks, limitations, pool, P, sheet, write) -> dict:
    from . import avaudio, avsfx, avvisual, expect, probe, srt
    from .config import Settings

    video = pool.submit(_staged(P, "verify.decode_video", _decode_video, film))
    with P.stage("verify.decode_audio"):
        aerr = _audio_decode_error(film)
    info = ffprobe(film)
    want = mf["film"]
    try:
        exp = expect.build(out_dir, mf)
        legacy = None
    except expect.LegacyManifest as exc:
        exp, legacy = None, str(exc)
    except (AetherError, ValueError, KeyError, TypeError) as exc:
        exp, legacy = None, None
        checks["timeline"] = _st("FAIL", problems=[f"cannot build the expected schedule: {exc}"])

    probes_f, sheet_f, plans = {}, None, {}
    if exp is not None:
        plans = {sc.id: avvisual.ScenePlan(exp, sc) for sc in exp.scenes}
        chrome = Settings().chrome()
        for sc in exp.scenes:
            probes_f[sc.id] = pool.submit(_staged(P, "verify.dom_probe", _probe_one, probe, sc, plans[sc.id].times(), chrome, scene=sc.id))
        if sheet and write:
            sheet_f = pool.submit(_staged(P, "verify.sheet", _contact_sheet, film, exp, out_dir))

    num, den = map(int, (info["video"]["fps"] or "0/1").split("/"))
    hdr_fps = num / max(den, 1)
    fmt_ok = info["video"]["width"] == want["width"] and info["video"]["height"] == want["height"] and abs(hdr_fps - want["fps"]) < 0.01 and info["audio"] is not None
    checks["format"] = _st("PASS" if fmt_ok else "FAIL", width=info["video"]["width"], height=info["video"]["height"], fps=round(hdr_fps, 3), header_fps=round(hdr_fps, 3), frames=info["video"]["frames"],
                           audio=info["audio"], bytes=film.stat().st_size)

    if exp is None:
        frames, tb, verr = video.result()
        checks["decode"] = _st("FAIL" if (verr or aerr) else "PASS", frames=len(frames), video_error=verr, audio_error=aerr)
        for name in REQUIRED:
            checks.setdefault(name, _st("UNVERIFIED", reason=legacy or "no expected schedule"))
        if legacy:
            limitations.append(f"legacy generation: {legacy}; re-produce it to verify against A4 oracles")
    else:
        cont = info["duration"]
        adur = _audio_duration(film)
        dprob = []
        if abs(cont - exp.duration) > 1 / exp.fps + 1e-6:
            dprob.append(f"container {cont:.3f} s, expected {exp.duration:.3f} s")
        if adur is None or abs(adur - exp.duration) > AUDIO_TOL_S:
            dprob.append(f"audio {adur} s, expected {exp.duration:.3f} +- {AUDIO_TOL_S} s")
        checks["duration"] = _st("FAIL" if dprob else "PASS", container_s=round(cont, 4), audio_s=adur, expected_s=round(exp.duration, 4),
                                 expected_frames=exp.frames, scenes=[{"id": s.id, "authored_s": float(s.duration), "frames": s.frames} for s in exp.scenes],
                                 problems=dprob)
        checks["timeline"] = _st("FAIL" if exp.problems else "PASS", lines=len(exp.lines), scenes=len(exp.scenes), problems=exp.problems[:30])

        # A7 / AC-14: film and clips are decoded to temporary 16 kHz WAVs and read in windows (bounded memory).
        with ExitStack() as audio:
            with P.stage("verify.audio_decode", lines=len(exp.lines), duration_s=round(float(exp.duration), 3)):
                src, clips = audio.enter_context(avaudio.decoded(film, [*exp.lines, *exp.sfx]))
            sfx_audio = None
            with P.stage("verify.audio"):
                try:
                    if isinstance(src, ValueError):
                        raise src
                    dlg, mix = avaudio.check_dialogue(exp, src, clips)
                    if exp.sfx:
                        sfx_audio = avaudio.check_sfx(exp, src, clips, float(mix.get("dialogue_gain") or 0.0))
                except ValueError as e:
                    dlg = mix = {"status": "FAIL", "problems": [str(e)]}
            checks["dialogue"] = _st(dlg.pop("status"), **dlg)
            checks["audio_mix"] = _st(mix.pop("status"), **mix)

            entries = [(ln.start, ln.end, ln.text) for ln in exp.lines]
            srt_path = out_dir / "film.srt"
            if exp.subtitles:
                checks["subtitles"] = _st(**srt.compare(srt_path, entries, exp.duration)) if srt_path.is_file() else _st("FAIL", problems=["film.srt missing"])
            else:
                checks["subtitles"] = _st("NOT_APPLICABLE" if not srt_path.exists() else "FAIL", reason="subtitles disabled",
                                          problems=[] if not srt_path.exists() else ["film.srt exists although subtitles are disabled"])
            with P.stage("verify.cues"):
                checks["cues"] = _check_cues(exp, clips)

        # the full decode ran beside the audio checks and the probes; it finishes before the visual checks start their
        # own crop decoding (overlapping the two decoders slowed both: A7 measurement)
        frames, tb, verr = video.result()
        checks["decode"] = _st("FAIL" if (verr or aerr) else "PASS", frames=len(frames), video_error=verr, audio_error=aerr)
        checks["frames"] = _check_frames(frames, tb, exp)
        del frames

        probes, perr = {}, {}
        with P.stage("verify.dom_probe_wait", scenes=len(exp.scenes)):
            for sc in exp.scenes:                                     # scene order, as the serial loop
                res, err = probes_f[sc.id].result()
                if err is None:
                    probes[sc.id] = res
                else:
                    perr[sc.id] = err
        checks["sfx"] = _st(**avsfx.verdict(exp, sfx_audio, avsfx.check_schedule(exp, probes, perr)))
        # A7 / AC-14: crops are decoded on demand scene by scene (avvisual.StreamedCrops): memory follows the largest
        # scene, not the film. A short film fails extraction for every scene, as with the former single-pass grab.
        with P.stage("verify.visual") as rec:
            req, index = avvisual.requests_for(exp, plans, probes)
            crops = avvisual.StreamedCrops(film, req, index, exp.width, exp.height)
            try:
                results = _visual_checks(avvisual, exp, plans, probes, crops, index, perr)
            except ValueError as e:
                perr = {sc.id: f"frame extraction failed: {e}" for sc in exp.scenes}
                results = _visual_checks(avvisual, exp, plans, probes, {}, {}, perr)
            finally:
                crops.close()
            rec.update(requested_frames=len(req), crops=sum(len(v) for v in req.values()), decoded_frames=crops.decoded_frames,
                       restarts=crops.restarts, resident_peak_mb=round(crops.peak_bytes / 2**20, 1))
            for name, res in results:
                checks[name] = _st(res.pop("status"), **res)
        if checks["captions"]["status"] == "PASS":
            limitations.append(checks["captions"]["limitation"])
        limitations.append("dialogue: acoustic correspondence with the source recordings, not word intelligibility (no ASR)")
        if any(ln.narrator for ln in exp.lines):
            limitations.append("narrator lines: audio verified; no on-screen mouth (N/A)")

    stray = [n for n, k in (("film.srt", "srt"), ("film.jpg", "poster")) if not mf["output"].get(k) and (out_dir / n).exists()]
    missing = [n for n, k in (("film.srt", "srt"), ("film.jpg", "poster")) if mf["output"].get(k) and not (out_dir / n).is_file()]
    checks["sidecars"] = _st("FAIL" if stray or missing else "PASS", stray=stray, missing=missing)
    checks = {k: checks[k] for k in REQUIRED if k in checks}

    if sheet_f is not None:
        sheet_f.result()

    st = [c["status"] for c in checks.values()]
    status = "FAIL" if "FAIL" in st else ("UNVERIFIED" if "UNVERIFIED" in st else "PASS")
    report = {"schema": 2, "film": str(film), "status": status, "pass": status == "PASS", "checks": checks, "limitations": limitations}
    if write:                                   # A10 / SEC-3: the written report carries no local paths
        write_json(out_dir / "verify.json", portable(report, [(out_dir, ""), (ROOT, "<project>"), (Path.home(), "~")]))
    return report


def _contact_sheet(rec, film, exp, out_dir):
    times = [sc.offset + float(sc.duration) * 0.5 for sc in exp.scenes]
    sel = "+".join(f"eq(n\\,{int(t * exp.fps)})" for t in times)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(film), "-vf", f"select='{sel}',scale=640:-2,tile={len(times)}x1",
                    "-frames:v", "1", "-fps_mode", "passthrough", str(out_dir / "continuity.png")], capture_output=True)


def _visual_checks(avvisual, exp, plans, probes, crops, index, perr) -> list:
    return [("mouth", avvisual.check_mouth(exp, plans, probes, crops, index, perr)),
            ("motion", avvisual.check_motion(exp, plans, probes, crops, index, perr)),
            ("continuity", avvisual.check_continuity(exp, probes, perr)),
            ("captions", avvisual.check_captions(exp, plans, probes, perr))]


def _audio_duration(film: Path) -> float | None:
    proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration", "-of", "json", str(film)],
                          capture_output=True, text=True)
    try:
        return round(float(json.loads(proc.stdout)["streams"][0]["duration"]), 4)
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def status_of(report: dict) -> str:
    """PASS / FAIL / UNVERIFIED of a report (older reports only carry a boolean 'pass')."""
    return report.get("status") or ("PASS" if report.get("pass") else "FAIL")


def summary(report: dict) -> str:
    rows = []
    for name, c in report["checks"].items():
        st = c.get("status") or ("PASS" if c.get("pass") else "FAIL")
        why = c.get("reason") or "; ".join((c.get("problems") or [])[:2])
        rows.append(f"  {st:<14} {name}" + (f"  ({why[:110]})" if why and st != "PASS" else ""))
    return "\n".join(rows + [f"  => {status_of(report)}  ({report['film']})"])
