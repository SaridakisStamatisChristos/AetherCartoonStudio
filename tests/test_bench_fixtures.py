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


# ------------------------------------------------------------------------------------------------ A8 profile
sfx_spec = importlib.util.spec_from_file_location("sfx", ROOT / "scripts" / "bench" / "sfx.py")
sfx = importlib.util.module_from_spec(sfx_spec)
sfx_spec.loader.exec_module(sfx)


def test_a8_fixture_is_regenerated_byte_identically_and_a7_is_unchanged():
    committed = (ROOT / "examples" / "bench" / "longform-a8-1min.screenplay.json").read_bytes().replace(b"\r\n", b"\n")
    assert longform.dumps(longform.build(1, profile="a8")).encode("utf-8") == committed
    assert longform.build(2) == longform.build(2, profile="a7")


def test_a8_fixture_has_sounds_and_one_intentional_reuse():
    doc = longform.build(1, profile="a8")
    kinds = [sc["id"].split("-", 1)[1] for sc in doc["scenes"]]
    assert kinds[:3] == ["narrated", "quiet", "chat"]
    sounds = [sc["sounds"] for sc in doc["scenes"] if "sounds" in sc]
    assert len(sounds) == 3
    acts = {a for sc in doc["scenes"] for t in sc["script"] for u in (t.get("together") or [t]) for a in (u.get("do") or [])[:1]}
    keys = {k.split(".", 1)[-1] for s in sounds for k in s}
    assert keys & acts == keys, "every sound key is triggered by an action in the fixture"
    said = [(u["who"], u["say"]) for sc in doc["scenes"] for t in sc["script"] for u in (t.get("together") or [t]) if "say" in u]
    repeated = [x for x in set(said) if said.count(x) > 1]
    assert len(repeated) == 1, repeated
    files = {(v if isinstance(v, str) else v["file"]) for s in sounds for v in s.values()}
    assert all((ROOT / "examples" / "bench" / f).is_file() for f in files)


def test_committed_sfx_match_a_regeneration_within_one_lsb():
    import numpy as np
    import soundfile as sf

    for name in sfx.SOUNDS:
        data, sr = sf.read(str(ROOT / "examples" / "bench" / "sfx" / f"{name}.wav"), dtype="int16")
        regen = sfx.render(name)
        assert sr == sfx.SR and data.shape == regen.shape
        assert int(np.max(np.abs(data.astype(int) - regen.astype(int)))) <= 1, name
