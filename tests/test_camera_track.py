"""C6 native camera ingress: data admission, not rendered framing evidence."""
import copy

import pytest

from aethercartoon import foundry, screenplay
from aethercartoon.config import AetherError
from test_foundry_adoption import pin


def entry(**changes):
    return {"start": 0, "duration": 2, "preset": {"id": "dolly_in", "digest": "a" * 64}, **changes}


def test_native_track_is_deep_copied_into_screenplay():
    environment = {"schemaVersion": 1, "id": "park", "assetDigest": "b" * 64,
                   "aspect": "16:9", "lighting": "day"}
    data = {"id": "camera", "scenes": [{"id": "one", "foundryEnvironment": environment,
            "cameraTrack": [entry()], "characters": [{"name": "hero", "mark": "center"}],
            "script": [{"who": "hero", "do": [["idle", 2]]}]}]}
    library = {"hero": {"foundry": pin(), "height": 300, "voice": "af_heart"}}
    plan = screenplay.parse(data, None, library=library)
    assert plan.scenes[0].upstream["cameraTrack"] == [entry()]
    plan.scenes[0].upstream["cameraTrack"][0]["preset"]["digest"] = "c" * 64
    assert data["scenes"][0]["cameraTrack"] == [entry()]
    del data["scenes"][0]["foundryEnvironment"]
    with pytest.raises(AetherError, match="requires a Foundry environment"):
        screenplay.parse(data, None, library=library)


def test_static_empty_track_and_adjacent_millisecond_intervals():
    assert foundry.validate_camera_track([], "track", []) == []
    rows = [entry(duration=.15), entry(start=.15, duration=.15)]
    assert foundry.validate_camera_track(rows, "track", []) == rows
    # Integer ticks avoid binary addition classifying 0.1+0.2 as an overlap.
    rows = [entry(start=.1, duration=.2), entry(start=.3, duration=.2)]
    assert foundry.validate_camera_track(rows, "track", []) == rows


@pytest.mark.parametrize("row,match", [
    (entry(start=True), "number"),
    (entry(duration=False), "number"),
    (entry(duration=float("nan")), "finite"),
    (entry(start=-.1), ">="),
    (entry(duration=0), ">="),
    (entry(duration=40.001), "<="),
    (entry(start=.0005), "milliseconds"),
    (entry(duration=.1505), "milliseconds"),
    (entry(start=119, duration=2), "120 seconds"),
    (entry(preset={"id": "speaker_close", "digest": "a" * 64}), "native world"),
    (entry(preset={"id": "dolly_in", "digest": "A" * 64}), "lowercase"),
    (entry(preset={"id": "dolly_in", "digest": "a" * 64, "zoom": 99}), "unknown key"),
    (entry(target="hero"), "unknown key"),
    (entry(code="alert(1)"), "unknown key"),
    (entry(preset={"id": "follow_mark", "digest": "a" * 64}, target="hero"), "mechanical sequence"),
    (entry(preset={"id": "follow_mark", "digest": "a" * 64}), "missing required"),
])
def test_invalid_camera_data_is_rejected(row, match):
    with pytest.raises(AetherError, match=match):
        foundry.validate_camera_track([row], "track", [])


def test_overlaps_limits_and_missing_tracking_sequence():
    for rows in ([entry(), entry(start=1.999)], [entry()] * 33):
        with pytest.raises(AetherError):
            foundry.validate_camera_track(rows, "track", [])
    row = entry(preset={"id": "follow_mark", "digest": "a" * 64}, target="robot")
    with pytest.raises(AetherError, match="mechanical sequence"):
        foundry.validate_camera_track([row], "track", [{"name": "robot", "steps": []}])
    actors = [{"name": "robot", "steps": [{"action": ["walk", 20]}]}]
    original = copy.deepcopy(row)
    assert foundry.validate_camera_track([row], "track", actors) == [original]

