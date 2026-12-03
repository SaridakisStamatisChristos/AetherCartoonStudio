import copy
import json
import socket
import pytest
from aethercartoon.config import AetherError
from aethercartoon.narrative_planner import make_plan,template_draft,validate_context
from aethercartoon.project_schema import decode
from test_project_state import brief


def fixture(mode="short",dialogue_mode="dialogue"):
    b=brief()
    b["data"].update(mode=mode,language="en",duration_seconds=[4,8],genre={"lesson":"educational","dialogue":"comedy","short":"adventure","clip":"dialogue","episode":"historical fiction"}[mode])
    b["data"]["sources"]=[{"id":"source-a","note":"Owner-provided note: water freezes at 0 C at standard atmospheric pressure."}]
    context={"characters":[{"id":"mia","voice":"voice-a","actions":["idle","walk"],"narrator":dialogue_mode=="narrator"}],
             "locations":["park"],"assets":[],"constraints":{"max_scenes":200,"max_cast":1,
             "dialogue_mode":dialogue_mode,"age_suitability":"family","required_beats":["beat-a"],"forbidden_actions":[]},
             "voice_profiles":[{"id":"voice-a","language":"en","words":20,"seconds":10,"evidence_sha256":"a"*64}]}
    row={"id":"scene-a","goal":"Observe a change","conflict":"A question","change":"Question answered","entry":"unknown","exit":"known",
         "location_id":"park","cast":["mia"],"beats":["beat-a"],"assets":[],"estimated_seconds":6,"shot_intent":"wide",
         "dialogue":[] if dialogue_mode=="silent" else [{"id":"line-a","speaker":"mia","text":"We found the answer today.","claim_sources":["source-a"] if mode=="lesson" else []}],
         "actions":[{"id":"action-a","subject":"mia","action":"idle","start_seconds":0,"end_seconds":5}],
         "silence_seconds":5 if dialogue_mode=="silent" else 2.5}
    return b,context,{"theme":"Discovery","logline":"A question finds an answer.","scenes":[row]}


def plan(b,c,t):
    return decode(make_plan(b,c,template_draft(b,c,t),run_id="run-a").raw)


@pytest.mark.parametrize("mode",["clip","dialogue","lesson","short","episode"])
def test_mode_fixture(mode,monkeypatch):
    monkeypatch.setattr(socket,"socket",lambda *a,**k:pytest.fail("network"))
    b,c,t=fixture(mode)
    v=plan(b,c,t)
    assert v["status"]=="REVIEW_REQUIRED"
    assert v["quality"]=="UNREVIEWED"
    assert v["timing"]["estimated_seconds"]==5
    assert v["artifacts"][1]["data"]["dialogue"][0]["text"]=="We found the answer today."
    assert v==plan(b,c,t)


@pytest.mark.parametrize("mode",["silent","narrator"])
def test_silent_and_narration(mode):
    b,c,t=fixture(dialogue_mode=mode)
    v=plan(b,c,t)
    assert bool(v["artifacts"][1]["data"]["dialogue"])==(mode=="narrator")


def test_lesson_unsourced_is_flagged():
    b,c,t=fixture("lesson")
    t["scenes"][0]["dialogue"][0]["claim_sources"]=[]
    assert "UNSOURCED_LESSON_LINE:line-a" in plan(b,c,t)["review_flags"]


def test_duration_not_faked():
    b,c,t=fixture()
    b["data"]["duration_seconds"]=[8,10]
    v=plan(b,c,t)
    assert v["status"]=="DURATION_MISMATCH"
    assert v["timing"]["estimated_seconds"]==5


@pytest.mark.parametrize("mutate",[
    lambda b,c,t:t["scenes"][0]["actions"][0].update(action="fly"),
    lambda b,c,t:t["scenes"][0].update(location_id="unknown"),
    lambda b,c,t:t["scenes"][0].update(beats=[]),
    lambda b,c,t:t["scenes"][0]["dialogue"][0].update(speaker="stranger"),
    lambda b,c,t:t["scenes"][0]["dialogue"][0].update(claim_sources=["missing"]),
    lambda b,c,t:c.update(voice_profiles=[]),
    lambda b,c,t:c["constraints"].update(forbidden_actions=["idle"]),
    lambda b,c,t:t["scenes"][0]["actions"][0].update(end_seconds=7),
    lambda b,c,t:t["scenes"][0]["dialogue"][0].update(text="word "*100),
])
def test_bad_proposals_fail(mutate):
    b,c,t=fixture()
    mutate(b,c,t)
    with pytest.raises(AetherError):
        plan(b,c,t)


def test_user_authored_edit_preserved():
    b,c,t=fixture()
    t["scenes"][0]["dialogue"][0]["text"]="The answer belongs to us."
    result=plan(b,c,t)
    assert result["artifacts"][1]["data"]["dialogue"][0]["text"]=="The answer belongs to us."


def test_long_episode_and_scene_limit():
    b,c,t=fixture("episode")
    base=t["scenes"][0]
    t["scenes"]=[]
    for i in range(60):
        row=copy.deepcopy(base)
        row.update(id=f"scene-{i+1}",entry="known" if i else "unknown")
        t["scenes"].append(row)
    b["data"]["duration_seconds"]=[295,305]
    v=plan(b,c,t)
    assert len(v["artifacts"])==61
    assert v["timing"]["estimated_seconds"]==300
    c["constraints"]["max_scenes"]=59
    with pytest.raises(AetherError,match="SCENE_LIMIT"):
        plan(b,c,t)


def test_contradictory_entry():
    b,c,t=fixture()
    row=copy.deepcopy(t["scenes"][0])
    row.update(id="scene-b",entry="different")
    t["scenes"].append(row)
    with pytest.raises(AetherError,match="STATE_CONTRADICTION"):
        plan(b,c,t)
