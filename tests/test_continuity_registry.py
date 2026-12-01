"""A8 / NEW-A8-04: a cast member with no action steps has no timeline sequence, but is on screen. The continuity
check must see it through the probe's rig registry (characters/pets created on the page), and still catch a missing
or wrong rig."""
from types import SimpleNamespace

from aethercartoon import avvisual


def _case(tmp_path, sequences, rigs):
    sc = SimpleNamespace(id="s", evidence=tmp_path, cast={"mia": {"rig": "girl", "voice": "af_heart"}, "dr_lee": {"rig": "vet", "voice": "af_bella"}})
    exp = SimpleNamespace(scenes=[sc], library={"mia": {"rig": "girl"}, "dr_lee": {"rig": "vet"}})
    return avvisual.check_continuity(exp, {"s": {"sequences": sequences, "rigs": rigs}}, {})


def test_idle_cast_member_is_seen_through_the_registry(tmp_path):
    seq = [{"host": "mia", "rig": "girl"}]
    assert _case(tmp_path, seq, [{"host": "mia", "rig": "girl"}, {"host": "dr_lee", "rig": "vet"}])["status"] == "PASS"
    assert _case(tmp_path, seq, None)["status"] == "FAIL"                                        # A4-A8 behaviour without a registry
    missing = _case(tmp_path, seq, [{"host": "mia", "rig": "girl"}])
    assert missing["status"] == "FAIL" and any("dr_lee" in p and "no rig" in p for p in missing["problems"])
    wrong = _case(tmp_path, seq, [{"host": "mia", "rig": "girl"}, {"host": "dr_lee", "rig": "boy"}])
    assert wrong["status"] == "FAIL" and any("'boy'" in p for p in wrong["problems"])
    extra = _case(tmp_path, seq, [{"host": "mia", "rig": "girl"}, {"host": "dr_lee", "rig": "vet"}, {"host": "sam", "rig": "boy"}])
    assert extra["status"] == "FAIL" and any("unexpected rig host 'sam'" in p for p in extra["problems"])
