"""Independent frozen-fixture counterexamples for the C0 report gate."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "campaign_c"))
import c0_pair as C

FIXTURES = json.loads((ROOT / "tests/fixtures/reference/SUITE.json").read_text(encoding="utf-8"))["fixtures"]


def report(variant, pin):
    h = "a" * 64
    return {
        "variant": variant, "status": "PASS",
        "inventory": {"effective_character_pin": pin, "character": {"commit": pin, "dirty": [], "content_sha256": h},
                      "source_commit": "b" * 40, "lock_sha256": h, "python": "3.11.9", "node": "22.17.0",
                      "ffmpeg": "9.1", "renderer_cli": "0.9.52", "files": {"tools/action-catalog.json": h}},
        "fixtures": {
            f["id"]: {"status": "PASS", "problems": [], "observed": {
                **copy.deepcopy(f), "film_sha256": h, "video_decoded": "SHA256=" + h,
                "audio_decoded": "SHA256=" + h, "subtitles_sha256": h,
                "cue_files": {"cue": h} if f["lines"] else {},
            }} for f in FIXTURES if f["id"] in C.SELECTED
        },
    }


def reports():
    return report("old", C.OLD), report("current", C.NEW)


def test_paired_frozen_facts_match():
    assert C.pair(*reports())["status"] == "PASS"


@pytest.mark.parametrize("mutate", [
    lambda a, b: b["fixtures"].pop("acceptance"),
    lambda a, b: b["inventory"]["character"].update(commit=C.OLD),
    lambda a, b: b["inventory"]["character"].update(dirty=["changed"]),
    lambda a, b: [r["inventory"].pop("source_commit") for r in (a, b)],
    lambda a, b: b["inventory"].update(ffmpeg="other"),
    lambda a, b: b["fixtures"]["acceptance"]["observed"].update(video_decoded="SHA256=" + "b"*64),
    lambda a, b: [r["fixtures"]["acceptance"]["observed"].update(video_decoded=None) for r in (a, b)],
    lambda a, b: [r["fixtures"]["acceptance"]["observed"].update(cue_files={}) for r in (a, b)],
    lambda a, b: [r["fixtures"]["acceptance"]["observed"]["checks"].update(mouth="NOT_APPLICABLE") for r in (a, b)],
    lambda a, b: [r["fixtures"]["acceptance"]["observed"].update(frames=1) for r in (a, b)],
    lambda a, b: [r["fixtures"]["acceptance"]["observed"]["lines"][0].update(text="wrong") for r in (a, b)],
    lambda a, b: b["fixtures"]["acceptance"].update(status="FAIL"),
])
def test_false_acceptance_rejected(mutate):
    a, b = reports()
    mutate(a, b)
    result = C.pair(a, b)
    assert result["status"] == "FAIL" and result["failures"]
