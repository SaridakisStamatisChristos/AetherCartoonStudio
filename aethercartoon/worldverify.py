"""Independent authored-track expectations for ACE's two mechanical families.

No engine modules or compiler-generated sequence plans are used for expectations.
Positions use the documented 400x330 rig frame, 292 ground anchor and millisecond
step times. Rendered movement is checked separately by the pixel motion oracle.
"""
from __future__ import annotations

import math


def smooth(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def expected_pose(actor: dict, t: float) -> dict:
    profile = actor["ref"]["definition"]["profile"]
    if profile not in ("survey_rover", "service_automaton"):
        raise ValueError(f"unsupported mechanical profile {profile!r}")
    wheeled = profile == "survey_rover"
    distance, heading, wheel, local_x = 0.0, 1.0, 0.0, 200.0
    result = {"distance": distance, "heading": heading, "wheel": wheel, "local_x": local_x,
              "action": "idle", "args": [2], "f": 0.0}
    for step in actor["steps"]:
        if t < step["start"]:
            break
        f = min(1.0, (t - step["start"]) / step["duration"])
        name, *args = step["action"]
        advance, new_heading, new_wheel = 0.0, heading, wheel
        if name == "walk":
            fraction = f if wheeled else sum(smooth(4 * f - i) for i in range(4)) / 4
            advance = args[0] * fraction
            if wheeled:
                new_wheel += args[0] * f / 14
        elif name == "turn":
            target = -1 if args[0] == "left" else 1
            new_heading += (target - heading) * smooth(f)
        local_x = 200 + advance
        result = {"distance": distance + advance, "heading": new_heading, "wheel": new_wheel, "local_x": local_x,
                  "action": name, "args": args, "f": f}
        if f < 1:
            return result
        distance += advance
        heading, wheel = new_heading, new_wheel
    return result


def check_mechanical(scene, probe: dict) -> list[str]:
    expected = getattr(scene, "mechanical", [])
    actual_world = probe.get("world") or {}
    actual_tracks = actual_world.get("mechanical", [])
    if not expected and not actual_tracks:
        return []
    problems = []

    def near(value, want, label, tolerance=1e-4):
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value - want) > tolerance:
            raise ValueError(f"{label}: expected {want:g}, got {value!r}")

    def segment(a, b, length, label):
        x, y = a["x"] - b["x"], a["y"] - b["y"]
        near(math.hypot(x, y), length, label)

    try:
        if not isinstance(actual_tracks, list) or len(actual_tracks) != len(expected):
            raise ValueError("mechanical track inventory differs")
        by_name = {row["name"]: row for row in actual_tracks}
        if len(by_name) != len(expected) or set(by_name) != {row["name"] for row in expected}:
            raise ValueError("mechanical track names differ")
        marks = {row["id"]: row for row in actual_world["definition"]["marks"]}
        if not probe.get("samples"):
            raise ValueError("no mechanical samples")
        for actor in expected:
            name, actual = actor["name"], by_name[actor["name"]]
            if {k: actual.get(k) for k in actor} != actor:
                raise ValueError(f"{name}: compiled track differs from authored steps or identity")
            mark = marks[actor["mark"]]
            for sample in probe["samples"]:
                rows = [r for r in sample.get("mechanical", []) if r.get("host") == name]
                if len(rows) != 1:
                    raise ValueError(f"{name}: missing or duplicate mechanical observation")
                observed = rows[0]
                pose = observed["pose"]
                want = expected_pose(actor, max(0.0, sample["t"] - scene.world_offset))
                near(pose["x"], want["local_x"], f"{name} local travel")
                near(pose["turn"], want["heading"], f"{name} heading")
                near(pose["wheel"], want["wheel"], f"{name} wheel arc")
                near(observed["spot"]["x"], mark["x"] + want["distance"] * actor["height"] / 330, f"{name} world travel")
                near(observed["spot"]["z"], mark["z"], f"{name} world depth")
                ground, projected = observed["ground"], observed["projected"]
                if not ground or not projected or len(ground) != 2 or len(projected) != 2:
                    raise ValueError(f"{name}: missing ground projection")
                near(math.hypot(ground[0] - projected[0], ground[1] - projected[1]), 0, f"{name} ground contact", 2)
                legged = actor["ref"]["definition"]["profile"] == "service_automaton"
                hip = 205 if legged else 238
                x, heading, f = want["local_x"], want["heading"], want["f"]
                near(pose["body"]["x"], x, f"{name} body x")
                near(pose["body"]["y"], hip - 30, f"{name} body y")
                near(pose["head"]["x"], x + heading * 5, f"{name} head x")
                near(pose["head"]["y"], hip - 77, f"{name} head y")
                arm = pose["arm"]
                near(arm["root"]["x"], x + heading * 23, f"{name} shoulder x")
                near(arm["root"]["y"], hip - 39, f"{name} shoulder y")
                tx, ty = x + heading * 40, hip + 17
                envelope = 0 if f in (0, 1) else math.sin(math.pi * f)
                if want["action"] == "signal":
                    tx += heading * 24 * envelope
                    ty -= 79 * envelope
                elif want["action"] == "reach":
                    q = smooth(1 - abs(2 * f - 1))
                    target = want["args"][0]
                    tx += (target["x"] - tx) * q
                    ty += (target["y"] - ty) * q
                near(arm["end"]["x"], tx, f"{name} gripper x")
                near(arm["end"]["y"], ty, f"{name} gripper y")
                near(pose["level"], envelope if want["action"] == "mood" else 0, f"{name} expression level")
                mood = want["args"][0] if want["action"] == "mood" and envelope else "neutral"
                if pose["mood"] != mood:
                    raise ValueError(f"{name}: wrong mood")
                segment(arm["root"], arm["joint"], 47 if legged else 43, f"{name} upper arm")
                segment(arm["joint"], arm["end"], 47 if legged else 43, f"{name} forearm")
                if not 0 <= arm["flex"] <= 150 + 1e-4:
                    raise ValueError(f"{name}: arm flex outside its joint limit")
                if len(pose["legs"]) != (2 if legged else 0):
                    raise ValueError(f"{name}: wrong mechanical topology")
                for leg in pose["legs"]:
                    segment(leg["root"], leg["joint"], 48, f"{name} thigh")
                    segment(leg["joint"], leg["end"], 48, f"{name} shin")
                    if not 0 <= leg["flex"] <= 125 + 1e-4 or not 274 - 1e-4 <= leg["end"]["y"] <= 284 + 1e-4:
                        raise ValueError(f"{name}: invalid foot contact or joint limit")
    except (KeyError, TypeError, ValueError, IndexError, OverflowError) as exc:
        problems.append(f"{scene.id}: mechanical verification: {exc}")
    return problems
