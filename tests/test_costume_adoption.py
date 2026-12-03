"""Intentional wardrobe edits preserve identity; corrupted evidence fails closed."""
import copy
import json
from types import SimpleNamespace

import pytest

from aethercartoon import avvisual, expect, foundry, screenplay
from aethercartoon.config import AetherError
from test_foundry_adoption import film, library, pin


def resign(value):
    value["digest"] = foundry.definition_digest(value["definition"], "fixture")
    return value


def wardrobe():
    value = pin()
    value["revision"] = value["definition"]["revision"] = 2
    value["definition"]["wardrobe"] = {"outfitId": "hoodie"}
    return resign(value)


def visual():
    value = wardrobe()
    value["kind"] = "visual"
    value["definition"] = {"family": "human", "base": value["definition"], "selection": {
        "schemaVersion": 1, "hair": None, "clothing": {"id": "lantern_robe", "digest": "1" * 64},
        "face": None, "expression": None, "accessories": [{"id": "star_pin", "digest": "2" * 64}]}}
    return resign(value)


@pytest.mark.parametrize("costume", [wardrobe, visual])
def test_costume_changes_wardrobe_with_stable_identity_and_voice(costume):
    data, lib = film(), library()
    data["scenes"].append(copy.deepcopy(data["scenes"][0]))
    data["scenes"][1]["id"] = "two"
    data["scenes"][1]["characters"] = [{"name": "hero", "costume": costume()}]
    plan = screenplay.parse(data, None, library=lib)
    first, second = plan.scenes
    assert first.appearances["hero"] == pin()
    assert second.appearances["hero"] == costume()
    assert second.upstream["characters"][0]["foundry"] == costume()
    assert "costume" not in second.upstream["characters"][0]
    assert first.cast == second.cast == {"hero": {"rig": "ace_fixture", "voice": "af_heart"}}
    assert first.lines[0].voice == second.lines[0].voice == "af_heart"
    second.upstream["characters"][0]["foundry"]["revision"] = 3
    assert lib["hero"]["foundry"] == pin() and second.appearances["hero"] == costume()


@pytest.mark.parametrize("field,value", [
    ("morphology", {"hairPreset": "bob"}), ("voice", {"voiceId": "different"}),
    ("capabilities", {"actions": ["wave"]}), ("visualFingerprint", "other"),
    ("seed", 45), ("displayName", "Someone else"), ("family", "pet"),
])
def test_costume_cannot_change_identity_fields_even_with_valid_digest(field, value):
    proposed = wardrobe()
    proposed["definition"][field] = value
    resign(proposed)
    with pytest.raises(AetherError, match="costume cannot change"):
        foundry.costume_pin(pin(), proposed, "scene.costume")


@pytest.mark.parametrize("field", ["hair", "face", "expression"])
def test_costume_cannot_replace_pinned_face_or_hair(field):
    proposed = visual()
    proposed["definition"]["selection"][field] = {"id": "another", "digest": "3" * 64}
    resign(proposed)
    with pytest.raises(AetherError, match=f"pinned {field}"):
        foundry.costume_pin(pin(), proposed, "scene.costume")


def test_costume_cannot_replace_character_or_spoof_digest():
    proposed = wardrobe()
    proposed["characterId"] = proposed["definition"]["characterId"] = "ace_another"
    resign(proposed)
    with pytest.raises(AetherError, match="character identity"):
        foundry.costume_pin(pin(), proposed, "scene.costume")
    proposed = wardrobe()
    proposed["digest"] = "0" * 64
    with pytest.raises(AetherError, match="does not match"):
        foundry.costume_pin(pin(), proposed, "scene.costume")


@pytest.mark.parametrize("mutation", [
    lambda s: s.pop("hair"), lambda s: s.update(schemaVersion=True),
    lambda s: s.update(accessories=[None]), lambda s: s.update(clothing={"id": "../escape", "digest": "1" * 64}),
])
def test_visual_pin_requires_complete_strict_selection(mutation):
    proposed = visual()
    mutation(proposed["definition"]["selection"])
    resign(proposed)
    with pytest.raises(AetherError):
        foundry.costume_pin(pin(), proposed, "scene.costume")


def test_costume_cannot_override_legacy_or_mechanical_identity():
    data = film()
    data["scenes"][0]["characters"] = [{"name": "hero", "costume": wardrobe()}]
    with pytest.raises(AetherError, match="requires a Foundry"):
        screenplay.parse(data, None, library={"hero": {"rig": "girl", "height": 600, "voice": "af_heart"}})
    from test_mechanical_adoption import film_and_library
    data, lib = film_and_library()
    data["scenes"][0]["characters"][1]["costume"] = wardrobe()
    with pytest.raises(AetherError, match="unknown key"):
        screenplay.parse(data, None, library=lib)


def test_native_world_mark_keeps_the_authored_costume():
    from test_foundry_adoption import environment
    data, lib = film(), library()
    lib["hero"]["height"] = 300
    data["scenes"][0].update(foundryEnvironment=environment(), characters=[{
        "name": "hero", "mark": "center", "costume": visual()}])
    scene = screenplay.parse(data, None, library=lib).scenes[0]
    assert scene.upstream["characters"] == [{"name": "hero", "height": 300, "mark": "center", "foundry": visual()}]
    assert scene.appearances == {"hero": visual()}


def test_continuity_accepts_only_authored_costume_not_identity_drift(tmp_path):
    sc = SimpleNamespace(id="one", evidence=tmp_path, cast={"hero": {"rig": "ace_fixture", "voice": "af_heart"}},
                         appearances={"hero": visual()})
    exp = SimpleNamespace(scenes=[sc], library=library())
    look = visual()["definition"]
    probe = {"sequences": [{"host": "hero", "rig": "actual_wardrobe_rig"}], "foundryRigs": [{
        "host": "hero", "rig": "actual_wardrobe_rig", "definition": look["base"], "selection": look["selection"]}]}
    assert avvisual.check_continuity(exp, {"one": probe}, {})["status"] == "PASS"
    probe["foundryRigs"][0]["definition"]["family"] = "pet"
    assert avvisual.check_continuity(exp, {"one": probe}, {})["status"] == "FAIL"


def synthetic_generation(root, costume):
    data = film()
    data["scenes"][0]["script"] = [{"who": "hero", "do": ["wave"]}]
    if costume:
        data["scenes"][0]["characters"] = [{"name": "hero", "costume": wardrobe()}]
    lib = library()
    (root / "screenplay.json").write_text(json.dumps(data), encoding="utf-8")
    (root / "library.json").write_text(json.dumps({"characters": lib}), encoding="utf-8")
    ev = root / "scenes" / "one"
    ev.mkdir(parents=True)
    (ev / "index.html").write_text('<div data-composition-id="one" data-duration="2"></div>', encoding="utf-8")
    (ev / "timings.json").write_text('{"duration":2,"lines":[]}', encoding="utf-8")
    plan = screenplay.parse(data, None, library=lib)
    return {"schema": 4, "film": {"width": plan.width, "height": plan.height, "fps": plan.fps},
            "scenes": [{"id": "one", "speech": []}]}


def test_missing_or_tampered_appearance_manifest_is_rejected(tmp_path):
    mf = synthetic_generation(tmp_path, True)
    assert "appearance_pins missing" in " ".join(expect.build(tmp_path, mf).problems)
    mf["appearance_pins"] = {"one": {"hero": foundry.pin_record(wardrobe())}}
    assert not expect.build(tmp_path, mf).problems
    mf["appearance_pins"]["one"]["hero"]["digest"] = pin()["digest"]
    assert "appearance_pins differ" in " ".join(expect.build(tmp_path, mf).problems)


def test_old_no_costume_foundry_generations_remain_supported(tmp_path):
    mf = synthetic_generation(tmp_path, False)
    assert not expect.build(tmp_path, mf).problems
    mf["appearance_pins"] = None
    assert "appearance_pins differ" in " ".join(expect.build(tmp_path, mf).problems)
