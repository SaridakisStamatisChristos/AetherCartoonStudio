"""A10: the frozen reference fixture suite (tests/fixtures/reference/SUITE.json, scripts/reference_suite.py) stays
consistent with the tracked screenplays, and its comparison rules reject what they claim to reject."""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import reference_suite as R  # noqa: E402

from aethercartoon import screenplay  # noqa: E402
from aethercartoon.config import Settings  # noqa: E402

SUITE = json.loads(R.SUITE.read_text(encoding="utf-8"))


def test_suite_pins_the_tracked_screenplays():
    assert {f["id"] for f in SUITE["fixtures"]} == set(R.SCREENPLAYS)
    for f in SUITE["fixtures"]:
        sp = ROOT / f["screenplay"]
        assert hashlib.sha256(sp.read_bytes()).hexdigest() == f["screenplay_sha256"], f"{f['id']}: screenplay changed; re-freeze or revert"


def test_suite_agrees_with_the_screenplays():
    s = Settings()
    for f in SUITE["fixtures"]:
        plan = screenplay.load(ROOT / f["screenplay"], s)
        assert [sc.id for sc in plan.scenes] == [x["id"] for x in f["scenes"]], f["id"]
        spoken = [(ln.scene, ln.who, ln.text) for sc in plan.scenes for ln in sc.lines]
        assert spoken == [(x["scene"], x["who"], x["text"]) for x in f["lines"]], f["id"]
        assert (plan.width, plan.height, plan.fps) == (f["format"]["width"], f["format"]["height"], f["format"]["fps"]), f["id"]
        assert all(v in ("PASS", "NOT_APPLICABLE") for v in f["checks"].values()), f["id"]


def test_compare_rules():
    ref = next(f for f in SUITE["fixtures"] if f["id"] == "acceptance")
    assert R.compare(ref, copy.deepcopy(ref)) == ([], [])
    obs = copy.deepcopy(ref)
    obs["lines"][0]["start"] += 0.03                                          # inside the tolerance: delta only
    problems, deltas = R.compare(ref, obs)
    assert not problems and len(deltas) == 1
    for mutate, what in [(lambda o: o["lines"][0].__setitem__("start", o["lines"][0]["start"] + 0.2), "moved"),
                         (lambda o: o["cast"]["mia"].__setitem__("voice", "bf_emma"), "cast"),
                         (lambda o: o["lines"].reverse(), "lines"),
                         (lambda o: o["scenes"][0].__setitem__("frames", o["scenes"][0]["frames"] + 1), "frames"),
                         (lambda o: o["checks"].__setitem__("mouth", "FAIL"), "verification"),
                         (lambda o: o["checks"].pop("motion"), "missing"),
                         (lambda o: o.__setitem__("lipsync_backend", "spectral"), "backend"),
                         (lambda o: o.__setitem__("screenplay_sha256", "0" * 64), "screenplay_sha256")]:
        obs = copy.deepcopy(ref)
        mutate(obs)
        problems, _ = R.compare(ref, obs)
        assert any(what in p for p in problems), (what, problems)
