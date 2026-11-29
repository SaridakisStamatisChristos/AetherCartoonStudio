"""Unit tests: screenplay validation, library continuity, upstream scene generation. No models, no rendering."""
import copy
import json
from pathlib import Path

import pytest

from aethercartoon import screenplay
from aethercartoon.config import AetherError, Settings

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "films" / "a-day-out.screenplay.json"


@pytest.fixture()
def settings():
    return Settings()


@pytest.fixture()
def data():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def test_example_parses(settings, data):
    plan = screenplay.parse(data, settings, source=EXAMPLE)
    assert plan.id == "a-day-out"
    assert [s.id for s in plan.scenes] == ["cafe", "clinic"]
    assert (plan.width, plan.height, plan.fps) == (1920, 1080, 30)
    assert plan.transition == "fade" and plan.transition_duration == 0.8
    assert sum(len(s.lines) for s in plan.scenes) == 13


def test_identity_comes_from_library(settings, data):
    plan = screenplay.parse(data, settings)
    lib = plan.library
    for sc in plan.scenes:
        for ch in sc.upstream["characters"]:
            entry = lib[ch["name"]]
            if entry.get("narrator"):
                assert ch == {"name": ch["name"], "narrator": True}
                continue
            assert ch.get("id") == entry.get("rig") or ch.get("species") == entry.get("species")
            assert ch["height"] == entry["height"]
            assert "voice" not in ch  # never the upstream Vietnamese TTS adapter


def test_recurring_character_same_rig_and_voice(settings, data):
    plan = screenplay.parse(data, settings)
    mia = [sc.cast["mia"] for sc in plan.scenes if "mia" in sc.cast]
    assert len(mia) == 2 and mia[0] == mia[1] == {"rig": "girl", "voice": "af_heart"}
    voices = {ln.voice for sc in plan.scenes for ln in sc.lines if ln.who == "mia"}
    assert voices == {"af_heart"}


def test_identity_override_rejected(settings, data):
    data["scenes"][0]["characters"][1]["voice"] = "am_adam"
    with pytest.raises(AetherError, match="come from the library"):
        screenplay.parse(data, settings)


def test_per_line_voice_rejected(settings, data):
    data["scenes"][0]["script"][1]["voice"] = "am_adam"
    with pytest.raises(AetherError, match="set by the library"):
        screenplay.parse(data, settings)


def test_unknown_character_rejected(settings, data):
    data["scenes"][0]["characters"].append({"name": "nobody"})
    with pytest.raises(AetherError, match="not in the character library"):
        screenplay.parse(data, settings)


def test_speaker_must_be_in_scene(settings, data):
    data["scenes"][0]["script"].append({"who": "sam", "say": "I am not here."})
    with pytest.raises(AetherError, match="not in this scene"):
        screenplay.parse(data, settings)


@pytest.mark.parametrize("key,value,match", [
    ("output", {"width": 1281, "height": 720}, "even"),
    ("output", {"fps": 0}, "fps"),
    ("output", {"width": 1080, "height": 1080}, "aspect"),
    ("output", {"quality": "ultra"}, "quality"),
    ("transition", {"kind": "spin"}, "kind"),
    ("bogus", 1, "unknown keys"),
])
def test_invalid_film_settings(settings, data, key, value, match):
    data[key] = value
    with pytest.raises(AetherError, match=match):
        screenplay.parse(data, settings)


def test_cli_overrides_resolution_and_fps(settings, data):
    plan = screenplay.parse(data, settings, overrides={"width": 1280, "height": 720, "fps": 24, "quality": "draft"})
    assert (plan.width, plan.height, plan.fps, plan.quality) == (1280, 720, 24, "draft")
    assert plan.canvas == (1920, 1080)  # the composition keeps its authored canvas; FFmpeg scales


def test_intro_only_on_first_and_outro_only_on_last(settings, data):
    data["intro"] = {"title": "A Day Out"}
    data["outro"] = {"title": "The End"}
    plan = screenplay.parse(data, settings)
    assert "intro" in plan.scenes[0].upstream and "outro" not in plan.scenes[0].upstream
    assert "outro" in plan.scenes[-1].upstream and "intro" not in plan.scenes[-1].upstream


def test_upstream_keys_subset_of_scene_py_schema(settings, data):
    top = {"id", "width", "height", "seed", "gap", "background", "characters", "props", "script", "camera", "captions", "layout",
           "music", "musicVolume", "set", "sides", "intro", "outro", "marks", "sounds", "hook"}
    for sc in screenplay.parse(data, settings).scenes:
        assert set(sc.upstream) <= top


def test_cut_transition_has_no_overlap(settings, data):
    data["transition"] = {"kind": "cut", "duration": 2}
    plan = screenplay.parse(data, settings)
    assert plan.transition is None and plan.transition_duration == 0.0


def test_together_lines_are_voiced(settings, data):
    data["scenes"][0]["script"].append({"together": [{"who": "mia", "say": "Bye!"}, {"who": "rosa", "do": ["wave"]}]})
    plan = screenplay.parse(data, settings)
    assert plan.scenes[0].lines[-1].text == "Bye!"


def test_parse_does_not_mutate_input(settings, data):
    before = copy.deepcopy(data)
    screenplay.parse(data, settings)
    assert data == before
