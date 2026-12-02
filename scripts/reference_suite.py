"""Frozen reference fixture suite (A10): a differential oracle for later engines (Campaign B / ACE fork).

    python scripts/reference_suite.py build <fixture-id>=<generation-dir> ...   # (re)freeze tests/fixtures/reference/SUITE.json
    python scripts/reference_suite.py check <fixture-id> <generation-dir>        # compare a new production with the reference

A fixture = a tracked screenplay (pinned by SHA-256) + what a QUALIFIED production of it showed: film format, scene ids
and frame counts, cast (rig, voice), every spoken line (scene, speaker, text, start/end), declared sound instances, and
the verification verdict per check. `check` reads a generation produced by any engine version and reports:
  contract  must match exactly: screenplay digest, format, scenes, cast, line order/speaker/text, sound count, and every
            verification check PASS or NOT_APPLICABLE (never FAIL / UNVERIFIED)
  timing    line start/end within LINE_TOL_S of the reference, scene frame counts within SCENE_FRAME_TOL; every delta is
            printed, so a deliberate timing change in a new engine is visible and reviewable
Exit 0 = contract and timing hold; 1 = a difference outside the rules. The verdicts in the suite come from `aether
verify` of that generation (the engine's independent oracle), not from this script.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "tests" / "fixtures" / "reference" / "SUITE.json"
LINE_TOL_S = 0.05            # Kokoro speech is seeded and deterministic (A6); 0.05 s allows container rounding only
SCENE_FRAME_TOL = 0          # authored scene timelines are exact (A4 frame oracle)
SCREENPLAYS = {"hello": "examples/films/hello.screenplay.json", "a-day-out": "examples/films/a-day-out.screenplay.json",
               "acceptance": "tests/fixtures/a4/acceptance.screenplay.json", "silent": "tests/fixtures/a4/silent.screenplay.json",
               "phonemes": "tests/fixtures/a5/phonemes.screenplay.json", "longform-a8-1min": "examples/bench/longform-a8-1min.screenplay.json"}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def observe(gen: Path) -> dict:
    """The comparable facts of one generation (manifest + verify.json)."""
    m = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
    v = json.loads((gen / "verify.json").read_text(encoding="utf-8"))
    f = m["film"]
    sounds = sum(1 for sc in m.get("scenes", []) for a in sc.get("assets", []) or []
                 for fld in (a.get("fields") or [a.get("field", "")]) if ".sounds." in fld)      # declared sound keys
    return {
        "screenplay_sha256": _sha(gen / "screenplay.json") if (gen / "screenplay.json").is_file() else None,
        "format": {"width": f["width"], "height": f["height"], "fps": f["fps"], "transition": f.get("transition")},
        "frames": m["output"].get("expected_frames"),
        "duration_s": m["output"].get("expected_duration", m["output"].get("duration")),
        "scenes": [{"id": s["id"], "frames": s["expected_frames"]} for s in m["scenes"]],
        "cast": {k: {"rig": c["rig"], "voice": c["voice"], "scenes": c["scenes"]} for k, c in sorted(m["cast"].items())},
        "lines": [{"scene": ln["scene"], "who": ln["who"], "text": ln["text"], "start": ln["start"], "end": ln["end"]}
                  for ln in m["output"].get("lines", [])],
        "sound_assets": sounds,
        "checks": {k: c["status"] for k, c in v["checks"].items()},
        "lipsync_backend": (m.get("lipsync") or {}).get("selected"),
        "engine": m.get("engine"),
    }


def build(specs: list[str]) -> int:
    fixtures = []
    for spec in specs:
        fid, _, gen = spec.partition("=")
        sp = ROOT / SCREENPLAYS[fid]
        obs = observe(Path(gen))
        if obs["screenplay_sha256"] != _sha(sp):
            raise SystemExit(f"{fid}: the generation was produced from another version of {sp.relative_to(ROOT)}")
        bad = {k: s for k, s in obs["checks"].items() if s not in ("PASS", "NOT_APPLICABLE")}
        if bad:
            raise SystemExit(f"{fid}: reference generations must be fully verified; {bad}")
        fixtures.append({"id": fid, "screenplay": SCREENPLAYS[fid], **obs})
    SUITE.parent.mkdir(parents=True, exist_ok=True)
    SUITE.write_text(json.dumps({"suite": 1, "line_tolerance_s": LINE_TOL_S, "scene_frame_tolerance": SCENE_FRAME_TOL,
                                 "fixtures": fixtures}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {SUITE.relative_to(ROOT)}: {len(fixtures)} fixtures")
    return 0


def compare(ref: dict, obs: dict) -> tuple[list[str], list[str]]:
    """(problems, timing deltas) of an observed generation against one reference fixture."""
    problems, deltas = [], []
    if obs.get("lipsync_backend") != ref.get("lipsync_backend"):        # line placement depends on the cue backend (A10:
        problems.append(f"lip-sync backend {obs.get('lipsync_backend')!r}, reference {ref.get('lipsync_backend')!r}: "  # 60 ms)
                        f"produce with --lipsync {ref.get('lipsync_backend')} to compare like with like")
    for k in ("screenplay_sha256", "format", "cast", "sound_assets"):
        if obs[k] != ref[k]:
            problems.append(f"{k}: {obs[k]!r} != reference {ref[k]!r}")
    if [s["id"] for s in obs["scenes"]] != [s["id"] for s in ref["scenes"]]:
        problems.append(f"scenes: {[s['id'] for s in obs['scenes']]} != {[s['id'] for s in ref['scenes']]}")
    else:
        for a, b in zip(obs["scenes"], ref["scenes"]):
            if a["frames"] != b["frames"]:
                deltas.append(f"scene {a['id']}: {a['frames']} frames (reference {b['frames']})")
                if abs(a["frames"] - b["frames"]) > SCENE_FRAME_TOL:
                    problems.append(f"scene {a['id']} frames {a['frames']} != {b['frames']}")
    key = lambda ln: (ln["scene"], ln["who"], ln["text"])
    if [key(x) for x in obs["lines"]] != [key(x) for x in ref["lines"]]:
        problems.append("lines (scene, speaker, text, order) differ from the reference")
    else:
        for a, b in zip(obs["lines"], ref["lines"]):
            d = max(abs(a["start"] - b["start"]), abs(a["end"] - b["end"]))
            if d > 1e-9:
                deltas.append(f"{a['scene']}/{a['who']} {a['text'][:30]!r}: start {a['start']} end {a['end']} (reference {b['start']}-{b['end']})")
            if d > LINE_TOL_S:
                problems.append(f"line {a['text'][:30]!r} moved by {d:.3f} s (> {LINE_TOL_S})")
    bad = {k: s for k, s in obs["checks"].items() if s not in ("PASS", "NOT_APPLICABLE")}
    if bad:
        problems.append(f"verification: {bad}")
    missing = sorted(set(ref["checks"]) - set(obs["checks"]))
    if missing:
        problems.append(f"checks missing from the report: {missing}")
    return problems, deltas


def check(fid: str, gen: Path) -> int:
    suite = json.loads(SUITE.read_text(encoding="utf-8"))
    ref = next((f for f in suite["fixtures"] if f["id"] == fid), None)
    if ref is None:
        raise SystemExit(f"unknown fixture {fid!r}; suite has {[f['id'] for f in suite['fixtures']]}")
    problems, deltas = compare(ref, observe(gen))
    for d in deltas:
        print("  delta", d)
    for p in problems:
        print("  DIFF ", p)
    print(f"{fid}: {'MATCHES the reference' if not problems else f'{len(problems)} difference(s)'}")
    return 0 if not problems else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["build"]:
        sys.exit(build(a[1:]))
    if a[:1] == ["check"] and len(a) == 3:
        sys.exit(check(a[1], Path(a[2])))
    print(__doc__)
    sys.exit(2)
