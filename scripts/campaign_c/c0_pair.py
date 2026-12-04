"""C0 exact-pin differential qualification; run only in disposable provisioned roots."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from aethercartoon.config import Settings, load_lock
from aethercartoon import screenplay
from aethercartoon.pipeline import Producer
from aethercartoon.publish import resolve
from aethercartoon.provenance import csb_fingerprint
from aethercartoon.cli import build_parser
import reference_suite as reference

HEX = re.compile(r"[0-9a-f]{64}\Z")
MEDIA_HASH = re.compile(r"SHA256=[0-9a-f]{64}\Z")

OLD = "59e01db29626fd90a265a8d4b5b30b45a7c4f133"
NEW = "47a402ba45d2af7a6d1b26669025c79fb0835eb2"
# Owner-scoped C0: one short two-scene film with overlapping speech, silence and fade.
SELECTED = frozenset({"acceptance"})
DEFERRED = sorted(set(reference.SCREENPLAYS) - SELECTED)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def command(args, timeout=600):
    return subprocess.check_output(args, cwd=ROOT, timeout=timeout).decode("utf-8").strip()


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def media_hash(film, stream, codec, extra=()):
    return command(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(film),
                    "-map", stream, "-c", codec, *extra, "-f", "hash", "-hash", "sha256", "-"])


def observed(gen):
    # The existing verifier already checks decoded geometry, cue application, audio
    # correspondence, timing and negative cases. Independent decoded stream hashes
    # below add a paired pixel/sample equality test without relying on manifest hashes.
    obs = reference.observe(gen)
    film = gen / "film.mp4"
    obs["film_sha256"] = sha(film)
    obs["video_decoded"] = media_hash(film, "0:v:0", "rawvideo", ("-pix_fmt", "rgb24", "-threads", "1"))
    obs["audio_decoded"] = media_hash(film, "0:a:0", "pcm_s16le")
    obs["subtitles_sha256"] = sha(gen / "film.srt") if (gen / "film.srt").is_file() else None
    obs["cue_files"] = {p.relative_to(gen).as_posix(): sha(p) for p in sorted(gen.glob("scenes/**/*.cues.js"))}
    if obs["lines"] and not obs["cue_files"]:
        raise RuntimeError("spoken fixture has no retained cue files")
    return obs


def inventory(char, settings):
    files = command(["git", "-C", str(char), "ls-files"]).splitlines()
    # Enumerate actual source surfaces, not aspirational catalog counts.
    relevant = [x for x in files if x.startswith(("foundry/", "characters/", "configs/"))
                or x in ("tools/action-catalog.json", "tools/scene.py", "tools/cues.py",
                         "dist/character.slim.js", "vendor/gsap.min.js", "LICENSE")]
    hashes = {x: sha(char / x) for x in relevant if (char / x).is_file()}
    if not hashes or "tools/action-catalog.json" not in hashes:
        raise RuntimeError("missing capability source inventory")
    registry = json.loads((char / "tools/action-catalog.json").read_text(encoding="utf-8"))
    import argparse as ap
    cli = sorted({k for action in build_parser()._actions if isinstance(action, ap._SubParsersAction)
                  for k in action.choices})
    return {"character": csb_fingerprint(char), "files": hashes, "action_registry": registry,
            "studio_cli": cli, "library": json.loads((settings.library_dir / "characters.json").read_text(encoding="utf-8")),
            "source_commit": command(["git", "rev-parse", "HEAD"]),
            "python": sys.version.split()[0], "node": command(["node", "--version"]),
            "ffmpeg": command(["ffmpeg", "-version"]).splitlines()[0],
            "lock_sha256": sha(ROOT / "aether.lock.json"), "effective_character_pin": settings.char_commit_pinned,
            "renderer_cli": settings.hyperframes_version}


def run(args):
    char = args.char_root.resolve()
    dest = args.work.resolve()
    if dest.exists():
        raise RuntimeError("qualification work root must not exist; preserve previous evidence")
    dest.mkdir(parents=True)
    args.report.mkdir(parents=True, exist_ok=True)
    lock = load_lock()
    if lock["dependencies"]["character-skill-build"]["commit"] != NEW:
        raise RuntimeError("current lock no longer matches C0 contract")
    pin = OLD if args.variant == "old" else NEW
    lock["dependencies"]["character-skill-build"]["commit"] = pin
    if command(["git", "-C", str(char), "rev-parse", "HEAD"]) != pin:
        raise RuntimeError("wrong character revision")
    if command(["git", "-C", str(char), "status", "--porcelain", "--untracked-files=all"]):
        raise RuntimeError("dirty character checkout")
    settings = Settings(char_root=char, offline=True, lock=lock,
                        cache_dir=dest/"cache", build_dir=dest/"build", output_dir=dest/"outputs")
    data = {"variant": args.variant, "status": "RUNNING", "inventory": inventory(char, settings), "fixtures": {}}
    report = args.report / (args.variant + ".json")
    write(report, data)
    suite = json.loads(reference.SUITE.read_text(encoding="utf-8"))
    fixtures = suite["fixtures"]
    if {f["id"] for f in fixtures} != set(reference.SCREENPLAYS) or len(fixtures) != 6:
        raise RuntimeError("frozen fixture suite changed")
    for fixture in fixtures:
        fid = fixture["id"]
        if fid not in SELECTED:
            continue
        start = time.monotonic()
        try:
            path = ROOT / reference.SCREENPLAYS[fid]
            if sha(path) != fixture["screenplay_sha256"]:
                raise RuntimeError("frozen screenplay hash mismatch")
            plan = screenplay.load(path, settings, {"lipsync": "rhubarb"})
            out = dest / "outputs" / fid
            result = Producer(settings, mode="strict", verify=True).produce(plan, out)
            if result["published"]["state"] != "verified":
                raise RuntimeError("production did not publish a verified generation")
            obs = observed(resolve(out))
            problems, deltas = reference.compare(fixture, obs)
            # A required PASS cannot silently become N/A.
            for k, v in fixture["checks"].items():
                if obs["checks"].get(k) != v:
                    problems.append("verification status changed: " + k)
            data["fixtures"][fid] = {"status": "FAIL" if problems else "PASS",
                                     "problems": problems, "timing_deltas": deltas, "observed": obs}
        except Exception as exc:
            # Paths and tracebacks remain on the runner; report class, not local paths.
            print(fid, type(exc).__name__, str(exc), file=sys.stderr)
            data["fixtures"][fid] = {"status": "FAIL", "error_type": type(exc).__name__}
        data["fixtures"][fid]["seconds"] = round(time.monotonic() - start, 3)
        write(report, data)
    data["status"] = "PASS" if set(data["fixtures"]) == SELECTED and all(x["status"] == "PASS" for x in data["fixtures"].values()) else "FAIL"
    write(report, data)
    return 0 if data["status"] == "PASS" else 1


def is_digest(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def pair(old, new):
    failures = []
    refs = {f["id"]: f for f in json.loads(reference.SUITE.read_text(encoding="utf-8"))["fixtures"]}
    expected = SELECTED
    if set(refs) != set(reference.SCREENPLAYS) or len(refs) != 6 or not expected <= set(refs):
        return {"status": "FAIL", "failures": ["frozen fixture inventory changed"], "comparisons": {}}
    refs = {fid: refs[fid] for fid in expected}
    for variant, data, pin in (("old", old, OLD), ("current", new, NEW)):
        if data.get("variant") != variant or data.get("status") != "PASS":
            failures.append(variant + " variant did not pass")
        inv = data.get("inventory", {})
        char = inv.get("character", {})
        if inv.get("effective_character_pin") != pin or char.get("commit") != pin:
            failures.append(variant + " wrong pin")
        if char.get("dirty") != [] or not is_digest(char.get("content_sha256")):
            failures.append(variant + " missing clean source fingerprint")
        if not is_digest(inv.get("lock_sha256")) or not re.fullmatch(r"[0-9a-f]{40}", str(inv.get("source_commit", ""))):
            failures.append(variant + " missing revision provenance")
        if any(not isinstance(inv.get(k), str) or not inv[k] for k in ("python", "node", "ffmpeg", "renderer_cli")):
            failures.append(variant + " missing toolchain")
        if not inv.get("files") or "tools/action-catalog.json" not in inv["files"]:
            failures.append(variant + " missing capability inventory")
        if set(data.get("fixtures", {})) != expected:
            failures.append(variant + " incomplete fixture coverage")
        for fid, fixture in refs.items():
            row = data.get("fixtures", {}).get(fid, {})
            obs = row.get("observed", {})
            if row.get("status") != "PASS" or row.get("problems") != []:
                failures.append(variant + "/" + fid + " not verified")
                continue
            try:
                problems, _ = reference.compare(fixture, obs)
                if problems or any(obs["checks"].get(k) != v for k, v in fixture["checks"].items()):
                    failures.append(variant + "/" + fid + " frozen oracle mismatch")
                if obs["frames"] != fixture["frames"] or abs(obs["duration_s"] - fixture["duration_s"]) > 0.0001:
                    failures.append(variant + "/" + fid + " frozen frame/duration mismatch")
                if not is_digest(obs.get("film_sha256")) or any(
                    not isinstance(obs.get(k), str) or MEDIA_HASH.fullmatch(obs[k]) is None
                    for k in ("video_decoded", "audio_decoded")
                ):
                    failures.append(variant + "/" + fid + " missing decoded-media digest")
                cues = obs.get("cue_files")
                if not isinstance(cues, dict) or (fixture["lines"] and not cues) or any(
                    not is_digest(v) for v in cues.values()
                ):
                    failures.append(variant + "/" + fid + " missing cue evidence")
                if obs.get("subtitles_sha256") is not None and not is_digest(obs["subtitles_sha256"]):
                    failures.append(variant + "/" + fid + " invalid subtitle digest")
            except (KeyError, TypeError, ValueError):
                failures.append(variant + "/" + fid + " malformed observation")
    for key in ("source_commit", "lock_sha256", "python", "node", "ffmpeg", "renderer_cli"):
        if old.get("inventory", {}).get(key) != new.get("inventory", {}).get(key):
            failures.append("unpaired environment: " + key)
    comparisons = {}
    for fid in sorted(expected):
        a = old.get("fixtures", {}).get(fid, {})
        b = new.get("fixtures", {}).get(fid, {})
        differences = []
        if a.get("status") != "PASS" or b.get("status") != "PASS":
            differences.append("unverified fixture")
        else:
            ao, bo = a.get("observed", {}), b.get("observed", {})
            for key in ("screenplay_sha256", "format", "frames", "duration_s", "scenes", "cast", "lines",
                        "sound_assets", "lipsync_backend", "video_decoded", "audio_decoded", "subtitles_sha256", "cue_files"):
                if key not in ao or key not in bo or ao[key] != bo[key]:
                    differences.append(key)
        comparisons[fid] = differences
        if differences:
            failures.append(fid + ": " + ", ".join(differences))
    return {"status": "FAIL" if failures else "PASS", "scope": "owner-approved Linux one-fixture pair",
            "deferred_fixtures": DEFERRED, "deferred_platforms": ["windows-2022"],
            "failures": failures, "comparisons": comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--variant", choices=("old", "current"), required=True)
    p.add_argument("--char-root", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p = sub.add_parser("compare")
    p.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        return run(args)
    result = pair(*(json.loads((args.report / (name + ".json")).read_text(encoding="utf-8"))
                    for name in ("old", "current")))
    write(args.report / "comparison.json", result)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
