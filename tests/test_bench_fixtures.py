"""A7: committed benchmark fixtures are exactly what the generator produces, and valid screenplays."""
import importlib.util
from pathlib import Path

import pytest

from aethercartoon.config import Settings
from aethercartoon.screenplay import load

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("longform", ROOT / "scripts" / "bench" / "longform.py")
longform = importlib.util.module_from_spec(spec)
spec.loader.exec_module(longform)


@pytest.mark.parametrize("minutes,name", [(2, "longform-2min.screenplay.json"), (5, "longform-5min.screenplay.json")])
def test_committed_fixture_is_regenerated_byte_identically(minutes, name):
    committed = (ROOT / "examples" / "bench" / name).read_bytes().replace(b"\r\n", b"\n")
    assert longform.dumps(longform.build(minutes)).encode("utf-8") == committed


def test_fixture_covers_the_a7_workload_features_and_validates(tmp_path):
    doc = longform.build(5)
    kinds = {sc["id"].split("-", 1)[1] for sc in doc["scenes"]}
    assert kinds == set(longform.KINDS)
    turns = [t for sc in doc["scenes"] for t in sc["script"]]
    said = [u["say"] for t in turns for u in (t.get("together") or [t]) if "say" in u]
    assert len(said) == len(set(said)), "sentences must be unique (no accidental speech-cache hits in a cold run)"
    assert any("together" in t for t in turns) and any(sc["captions"] is False for sc in doc["scenes"])
    assert len({u["who"] for t in turns for u in (t.get("together") or [t]) if "say" in u}) >= 5
    p = tmp_path / "f.screenplay.json"
    p.write_text(longform.dumps(doc), encoding="utf-8")
    plan = load(p, Settings())
    assert len(plan.scenes) == len(doc["scenes"]) and sum(len(s.lines) for s in plan.scenes) == len(said)
    assert longform.build(5) == doc and longform.build(5, seed=8) != doc            # deterministic in (minutes, seed)
