"""Studio's independent identity binding; no engine checkout, models or network."""
import copy
import hashlib
import json
from types import SimpleNamespace

import pytest

from aethercartoon import avvisual, foundry, screenplay
from aethercartoon.config import AetherError


def pin():
    definition = {"characterId": "ace_fixture", "revision": 1, "family": "human"}
    digest = hashlib.sha256(b'{"characterId":"ace_fixture","family":"human","revision":1}').hexdigest()
    return {"kind": "core", "characterId": "ace_fixture", "revision": 1, "digest": digest, "definition": definition}


def library():
    return {"hero": {"foundry": pin(), "height": 600, "voice": "af_heart"}}


def film():
    return {"id": "foundry", "scenes": [{"id": "one", "characters": ["hero"],
            "script": [{"who": "hero", "say": "Hello"}]}]}


def test_pin_digest_uses_ecmascript_number_spelling():
    data = {"z": -0.0, "b": 1e-7, "a": 1.0, "c": 1e20}
    canonical = b'{"a":1,"b":1e-7,"c":100000000000000000000,"z":0}'
    assert foundry.definition_digest(data, "pin") == hashlib.sha256(canonical).hexdigest()


def test_pinned_library_controls_identity_voice_and_scene_data():
    lib = library()
    plan = screenplay.parse(film(), None, library=lib)
    scene = plan.scenes[0]
    assert scene.cast["hero"] == {"rig": "ace_fixture", "voice": "af_heart"}
    actor = scene.upstream["characters"][0]
    assert actor == {"name": "hero", "height": 600, "foundry": pin()}
    assert scene.lines[0].voice == "af_heart"
    actor["foundry"]["definition"]["revision"] = 2
    assert lib["hero"]["foundry"] == pin()  # per-run scene data is a deep copy


@pytest.mark.parametrize("mutate,match", [
    (lambda p: p.update(digest="0" * 64), "does not match"),
    (lambda p: p.update(revision=True), "integer"),
    (lambda p: p.update(revision=2), "identity/revision"),
    (lambda p: p.update(script="run me"), "unknown key"),
    (lambda p: p["definition"].update(characterId="ace_another"), "identity/revision"),
    (lambda p: p["definition"].update(x=float("inf")), "finite"),
    (lambda p: p["definition"].update(x=2**53 + 1), "lossless"),
    (lambda p: p["definition"].update(x=10**400), "lossless"),
    (lambda p: p["definition"].update(__proto__={}), "unsafe key"),
])
def test_corrupt_or_ambiguous_pin_rejected(mutate, match):
    value = pin()
    mutate(value)
    with pytest.raises(AetherError, match=match):
        foundry.validate_pin(value, "library.hero.foundry")


@pytest.mark.parametrize("override", [{"rig": "girl"}, {"species": "dog"}, {"narrator": False}, {"wears": "hat"}])
def test_pinned_identity_cannot_mix_legacy_sources(override):
    lib = library()
    lib["hero"].update(override)
    with pytest.raises(AetherError, match="exclusively"):
        screenplay.parse(film(), None, library=lib)


def test_scene_cannot_override_pin_or_wardrobe():
    for extra, message in [({"foundry": pin()}, "come from the library"), ({"wears": "hat"}, "pinned wardrobe")]:
        data = film()
        data["scenes"][0]["characters"] = [{"name": "hero", **extra}]
        with pytest.raises(AetherError, match=message):
            screenplay.parse(data, None, library=library())


def test_nonhuman_speech_is_rejected_before_tts():
    lib = library()
    d = lib["hero"]["foundry"]["definition"]
    d["family"] = "pet"
    lib["hero"]["foundry"]["digest"] = foundry.definition_digest(d, "pin")
    with pytest.raises(AetherError, match="non-human speech"):
        screenplay.parse(film(), None, library=lib)


def test_continuity_compares_actual_factory_definition_and_sequence(tmp_path):
    lib = library()
    sc = SimpleNamespace(id="one", evidence=tmp_path, cast={"hero": {"rig": "ace_fixture", "voice": "af_heart"}})
    exp = SimpleNamespace(scenes=[sc], library=lib)
    observed = {"host": "hero", "rig": "generated_registry_id", "definition": pin()["definition"], "selection": None}
    probe = {"sequences": [{"host": "hero", "rig": "generated_registry_id"}], "foundryRigs": [observed]}
    check = lambda p: avvisual.check_continuity(exp, {"one": p}, {})
    assert check(probe)["status"] == "PASS"
    assert check({"sequences": probe["sequences"]})["status"] == "FAIL"  # metadata cannot be omitted
    wrong = copy.deepcopy(probe)
    wrong["foundryRigs"][0]["definition"]["characterId"] = "ace_another"
    assert check(wrong)["status"] == "FAIL"
    wrong = copy.deepcopy(probe)
    wrong["sequences"][0]["rig"] = "another_registry_id"
    assert check(wrong)["status"] == "FAIL"
    wrong = copy.deepcopy(probe)
    wrong["foundryRigs"].append(observed)
    assert check(wrong)["status"] == "FAIL"


def environment():
    return {"schemaVersion": 1, "id": "classroom", "assetDigest": "1" * 64, "aspect": "16:9", "lighting": "day"}


def test_world_uses_named_marks_and_library_height():
    data, lib = film(), library()
    data["scenes"][0]["foundryEnvironment"] = environment()
    data["scenes"][0]["characters"] = [{"name": "hero", "mark": "center"}]
    lib["hero"]["height"] = 300
    plan = screenplay.parse(data, None, library=lib)
    assert plan.scenes[0].upstream["characters"][0] == {"name": "hero", "height": 300, "foundry": pin(), "mark": "center"}
    assert plan.scenes[0].upstream["foundryEnvironment"] == environment()
    data["scenes"][0]["camera"] = False
    with pytest.raises(AetherError, match="cannot mix"):
        screenplay.parse(data, None, library=lib)
    del data["scenes"][0]["camera"]
    data["scenes"][0]["characters"][0]["mark"] = "on_roof"
    with pytest.raises(AetherError, match="unsupported native world mark"):
        screenplay.parse(data, None, library=lib)


def test_world_rejects_missing_marks_and_wrong_aspect():
    data, lib = film(), library()
    lib["hero"]["height"] = 300
    data["scenes"][0]["foundryEnvironment"] = environment()
    with pytest.raises(AetherError, match="named marks"):
        screenplay.parse(data, None, library=lib)
    data["scenes"][0]["characters"] = [{"name": "hero", "mark": "center"}]
    data["scenes"][0]["foundryEnvironment"]["aspect"] = "9:16"
    with pytest.raises(AetherError, match="match the canvas"):
        screenplay.parse(data, None, library=lib)


def test_continuity_checks_actual_world_definition(tmp_path):
    definition = {"id": "classroom", "geometry": 1}
    env = environment()
    env["assetDigest"] = hashlib.sha256(b'{"geometry":1,"id":"classroom"}').hexdigest()
    sc = SimpleNamespace(id="one", evidence=tmp_path, cast={}, world=env)
    exp = SimpleNamespace(scenes=[sc], library={})
    probe = {"world": {"definition": definition, "selection": env}, "sequences": []}
    check = lambda p: avvisual.check_continuity(exp, {"one": p}, {})
    assert check(probe)["status"] == "PASS"
    assert check({"sequences": []})["status"] == "FAIL"
    wrong = copy.deepcopy(probe)
    wrong["world"]["definition"]["geometry"] = 2
    assert check(wrong)["status"] == "FAIL"
    wrong = copy.deepcopy(probe)
    wrong["world"]["selection"]["lighting"] = "night"
    assert check(wrong)["status"] == "FAIL"
