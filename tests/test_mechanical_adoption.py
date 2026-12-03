"""Independent mechanical identity, clock and physical counterexamples."""
import copy
import hashlib
import json
from types import SimpleNamespace

import pytest

from aethercartoon import screenplay
from aethercartoon.config import AetherError
from aethercartoon.worldverify import check_mechanical, expected_pose


def pin():
    d = {"id": "ace_b82_fixture", "profile": "survey_rover", "schemaVersion": 1}
    digest = hashlib.sha256(json.dumps(d, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"kind": "mechanical", "characterId": d["id"], "revision": 1, "digest": digest, "definition": d}


def actor():
    return {"name": "robot", "ref": pin(), "mark": "partner", "height": 200,
            "steps": [{"start": .2, "duration": 1, "action": ["walk", 40]},
                      {"start": 1.5, "duration": 1, "action": ["turn", "left"]},
                      {"start": 2.5, "duration": 1, "action": ["walk", -20]},
                      {"start": 3.8, "duration": 1, "action": ["signal"]}]}


def film_and_library():
    from test_foundry_adoption import film, library, environment
    data, lib = film(), library()
    lib["hero"]["height"] = 300
    lib["robot"] = {"height": 200, "foundry": pin()}
    data["scenes"][0].update(foundryEnvironment=environment(), characters=[
        {"name": "hero", "mark": "center"}, {"name": "robot", "mark": "partner", "steps": actor()["steps"]}])
    return data, lib


def test_mechanical_cast_is_derived_from_the_library():
    data, lib = film_and_library()
    plan = screenplay.parse(data, None, library=lib)
    scene = plan.scenes[0]
    assert [c["name"] for c in scene.upstream["characters"]] == ["hero"]
    assert scene.upstream["mechanicalCast"] == [actor()]
    assert scene.cast["robot"] == {"rig": "ace_b82_fixture", "voice": None}
    data["scenes"][0]["script"].append({"who": "robot", "do": ["signal"]})
    with pytest.raises(AetherError, match="placement steps"):
        screenplay.parse(data, None, library=lib)


@pytest.mark.parametrize("patch,match", [
    ({"start": True}, "number"), ({"start": .00001}, "milliseconds"),
    ({"start": 1.1}, "overlap"), ({"duration": .1}, "must be >="),
    ({"action": ["fly"]}, "unknown mechanical"), ({"action": ["walk", 0]}, "signed distance"),
    ({"action": ["walk", True]}, "number"), ({"action": ["signal", 1]}, "no arguments"),
    ({"action": ["reach", {"x": 1, "y": 500}]}, "must be <="),
])
def test_bad_mechanical_steps_fail_before_production(patch, match):
    data, lib = film_and_library()
    data["scenes"][0]["characters"][1]["steps"][1].update(patch)
    with pytest.raises(AetherError, match=match):
        screenplay.parse(data, None, library=lib)


def test_adjacent_mechanical_steps_have_a_shared_boundary():
    data, lib = film_and_library()
    data["scenes"][0]["characters"][1]["steps"][1]["start"] = 1.2
    assert screenplay.parse(data, None, library=lib).scenes[0].upstream["mechanicalCast"]


@pytest.mark.parametrize("t,distance,local_x,heading", [
    (.1, 0, 200, 1), (.7, 20, 220, 1), (1.3, 40, 240, 1),
    (1.5, 40, 200, 1), (2, 40, 200, 0), (2.5, 40, 200, -1),
    (3.5, 20, 180, -1), (3.7, 20, 180, -1), (4.3, 20, 200, -1),
])
def test_wheeled_clock_uses_authored_distance_and_gaps(t, distance, local_x, heading):
    result = expected_pose(actor(), t)
    assert result["distance"] == pytest.approx(distance)
    assert result["local_x"] == pytest.approx(local_x)
    assert result["heading"] == pytest.approx(heading)
    assert result["wheel"] * 14 == pytest.approx(distance)


def test_legged_quarter_steps_and_reverse_travel():
    a = actor()
    a["ref"]["definition"]["profile"] = "service_automaton"
    assert expected_pose(a, .45)["distance"] == pytest.approx(10)
    assert expected_pose(a, .7)["distance"] == pytest.approx(20)
    assert expected_pose(a, 3.5)["distance"] == pytest.approx(20)
    assert expected_pose(a, 3.5)["wheel"] == 0


def observed():
    a = actor()
    # A frozen analytic two-link fixture: each segment is 43 units and the
    # gripper rests 17 units to the right and 56 below its shoulder.
    p = {"x": 220, "turn": 1, "wheel": 20/14, "profile": "survey_rover", "mood": "neutral", "level": 0,
         "body": {"x": 220, "y": 208}, "head": {"x": 225, "y": 161}, "legs": [],
         "arm": {"root": {"x": 243, "y": 199}, "joint": {"x": 221.3506685019216, "y": 236.15247563334523},
                 "end": {"x": 260, "y": 255}, "flex": 90}}
    sc = SimpleNamespace(id="world", mechanical=[a], world_offset=0)
    probe = {"world": {"mechanical": [copy.deepcopy(a)], "definition": {"marks": [{"id": "partner", "x": 120, "z": -560}]}},
             "samples": [{"t": .7, "mechanical": [{"host": "robot", "pose": p,
               "spot": {"x": 120 + 20*200/330, "z": -560}, "ground": [10, 20], "projected": [10, 20]}]}]}
    return sc, probe


def test_independent_physical_fixture_passes():
    sc, probe = observed()
    assert check_mechanical(sc, probe) == []


@pytest.mark.parametrize("damage", ["travel", "wheel", "heading", "joint", "ground", "steps", "missing"])
def test_physical_and_clock_defects_are_detected(damage):
    sc, probe = observed()
    row = probe["samples"][0]["mechanical"][0]
    if damage == "travel": row["spot"]["x"] += 1
    elif damage == "wheel": row["pose"]["wheel"] = 0
    elif damage == "heading": row["pose"]["turn"] = -1
    elif damage == "joint": row["pose"]["arm"]["joint"]["x"] += 3
    elif damage == "ground": row["ground"][1] += 5
    elif damage == "steps": probe["world"]["mechanical"][0]["steps"].pop()
    else: probe["samples"][0]["mechanical"] = []
    assert check_mechanical(sc, probe), damage
