"""A8: verification of per-action sound effects (the screenplay's scene "sounds" table).

The compiler (character-skill-build tools/scenelib/audio.py place_sounds) writes one <audio id="sound-N"> clip each
time an action step whose name matches a key starts ("who.action" wins over "action"), at the step start + "at", with
data-volume = the declared volume. Three independent questions, one verdict ("sfx"):

  binding   every compiled sound clip plays the bytes of a declared sound (manifest digest per screenplay key) at that
            sound's declared volume, for the WAV's length (expect.py, reported here);
  schedule  WHEN: from the DOM probe, which re-evaluates the composition's runtime timeline at verify time, every
            non-off action step of every rig that matches a declared key must have exactly one clip of that key's file
            and volume starting at step.start + at (+-SCHEDULE_TOL_S: 0.01 s rounding of data-start plus the probe's
            0.1 ms), and every clip must be such an instance (nothing missing, nothing extra);
  audio     the recording is in the film at that time and level (avaudio.check_sfx); extra audio fails audio_mix.

No declared sounds and no sound clips: NOT_APPLICABLE. A scene whose probe failed: its schedule is UNVERIFIED.
"""
from __future__ import annotations

SCHEDULE_TOL_S = 0.006


def _key(sounds: dict, who: str | None, name: str) -> str | None:
    if who is not None and f"{who}.{name}" in sounds:
        return f"{who}.{name}"
    return name if name in sounds else None


def check_schedule(exp, probes: dict, probe_errors: dict) -> list[dict]:
    from .probe import cast_name

    scenes = []
    for sc in exp.scenes:
        if not sc.sounds and not sc.sfx:
            continue
        if sc.id in probe_errors:
            scenes.append({"scene": sc.id, "status": "UNVERIFIED", "reason": probe_errors[sc.id]})
            continue
        want = []
        for seq in probes[sc.id].get("sequences", []):
            who = cast_name(seq["host"]) if seq.get("host") else None
            for st in seq.get("steps", []):
                if st.get("off"):
                    continue
                k = _key(sc.sounds, who, st.get("name", ""))
                if k is not None:
                    spec = sc.sounds[k]
                    want.append({"key": k, "who": who, "action": st["name"], "start": round(float(st["start"]) + spec["at"], 4),
                                 "sha256": spec["sha256"], "volume": spec["volume"]})
        want.sort(key=lambda w: w["start"])
        free = sorted(sc.sfx, key=lambda x: x.clip_start)
        problems, matched = [], 0
        for w in want:
            hit = next((x for x in free if x.sha256 == w["sha256"] and abs(x.volume - float(f"{w['volume']:g}")) <= 1e-9
                        and abs(x.clip_start - w["start"]) <= SCHEDULE_TOL_S), None)
            if hit is None:
                problems.append(f"{w['who']} {w['action']} at {w['start']:.3f} s: no {w['key']!r} sound clip plays then")
            else:
                free.remove(hit)
                matched += 1
        for x in free:
            problems.append(f"{x.clip_id} ({x.clip_src}) at {x.clip_start:.3f} s: no action step of a declared sound starts then")
        scenes.append({"scene": sc.id, "status": "FAIL" if problems else "PASS", "expected": len(want), "clips": len(sc.sfx),
                       "matched": matched, "problems": problems[:20]})
    return scenes


def verdict(exp, audio: list[dict] | None, schedule: list[dict] | None) -> dict:
    """Combine binding problems (exp.sfx_problems), the schedule per scene and the audio per clip into one check."""
    if not exp.sounds_declared and not exp.sfx and not exp.sfx_problems:
        return {"status": "NOT_APPLICABLE", "reason": "no sound effects in the screenplay"}
    audio, schedule = audio or [], schedule or []
    parts = [x["status"] for x in audio] + [x["status"] for x in schedule]
    if exp.sfx_problems or "FAIL" in parts:
        status = "FAIL"
    elif "UNVERIFIED" in parts or (exp.sfx and not audio):
        status = "UNVERIFIED"
    else:
        status = "PASS"
    return {"status": status, "clips": len(exp.sfx), "binding_problems": exp.sfx_problems[:20], "schedule": schedule,
            "audio": audio, "thresholds": {"schedule_tol_s": SCHEDULE_TOL_S}}
