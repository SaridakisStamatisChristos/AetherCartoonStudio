"""C4 historical references, bounded provenance and independent possession oracle."""
import copy
import random
import pytest
from aethercartoon.config import AetherError
from aethercartoon.canon import snapshot,project
from aethercartoon.canon_history import project_episode,verify_bundle
from aethercartoon.series_store import Series
from aethercartoon.project_schema import canonical,sha,decode
from test_canon import genesis,row,event,scene,ep,first,append


def history_fixture(tmp_path):
    g=genesis()
    s=Series.init(tmp_path/"series",g)
    original=first(g)
    head=append(s,original)
    current=s.inspect()["snapshot"]
    replay={"id":"recall","episode_revision":head,"scene_id":"one",
            "scene_sha256":sha(canonical(original["scenes"][0])),
            "presentation_start":0,"presentation_end":5}
    next_ep=ep("ep-two",current,[scene("two",10,20,5,15)])
    next_ep["flashbacks"]=[replay]
    return s,head,current,next_ep


def test_historical_flashback_no_duplicate_effects(tmp_path):
    s,h,b,e=history_fixture(tmp_path)
    r=s.preview("main",e)["result"]
    assert r["snapshot"]["event_ids"]==b["event_ids"]
    assert r["snapshot"]["state"]==b["state"]
    assert r["flashbacks"][0]["story_start"]==0
    assert r["flashbacks"][0]["source_revision"]==h
    new=append(s,e,h)
    assert s.inspect()["head"]==new
    path=tmp_path/"export.json"
    s.export("main",path)
    assert verify_bundle(decode(path.read_bytes()))["episodes"]==2


def test_flashback_only_keeps_snapshot(tmp_path):
    s,h,b,e=history_fixture(tmp_path)
    e["scenes"]=[]
    assert s.preview("main",e)["result"]["snapshot"]==b
    append(s,e,h)
    assert s.inspect()["snapshot"]==b


@pytest.mark.parametrize("mutate,code",[
    (lambda e:e["flashbacks"][0].update(episode_revision="0"*64),"FLASHBACK_ANCESTOR"),
    (lambda e:e["flashbacks"][0].update(scene_sha256="0"*64),"FLASHBACK_SOURCE"),
    (lambda e:e["flashbacks"][0].update(presentation_end=6),"PRESENTATION_OVERLAP"),
    (lambda e:e["flashbacks"][0].update(events=[]),"unknown"),
])
def test_bad_historical_reference_does_not_change_series(tmp_path,mutate,code):
    s,h,b,e=history_fixture(tmp_path)
    before=s.inspect()
    mutate(e)
    with pytest.raises(AetherError,match=code):
        append(s,e,h)
    assert s.inspect()==before


def test_exception_acknowledgement_does_not_change_truth():
    g=genesis()
    b=snapshot(g)
    e=first(g)
    e["scenes"][0]["claims"]=[dict(speaker=None,fact="secret-fact",value=False,kind="narrator")]
    initial=project(g,b,e)
    w=next(w for w in initial["warnings"] if w["code"]=="UNRELIABLE_NARRATOR")
    receipt={"warning_sha256":sha(canonical(w)),"evidence_sha256":"a"*64,"reason":"deliberately unreliable narrator"}
    e["exceptions"]=[receipt]
    result=project_episode(g,b,e)
    assert result["warnings"]==initial["warnings"]
    assert result["snapshot"]==initial["snapshot"]
    assert result["exceptions"]==[receipt]
    e["exceptions"][0]["warning_sha256"]="0"*64
    with pytest.raises(AetherError,match="EXCEPTION_SCOPE"):
        project_episode(g,b,e)
    e["scenes"][0]["claims"][0]["kind"]="objective"
    with pytest.raises(AetherError,match="FACT_CONTRADICTION"):
        project_episode(g,b,e)


def test_summary_from_exact_accepted_head(tmp_path):
    s,h,b,e=history_fixture(tmp_path)
    r=s.context("main",cast=["mia"],locations=["park"],facts=[],objects=["key"])
    assert r["summary_source_revision"]==h
    assert r["summary"]=="Reviewed episode ep-one"
    assert all(x["subject"]!="secret-fact" for x in r["state"])
    new=append(s,e,h)
    q=s.context("main",cast=["mia"],locations=["park"],facts=[],objects=["key"])
    assert q["summary_source_revision"]==new
    assert q["summary"]=="Reviewed episode ep-two"
    assert len(canonical(q))<128*1024


def test_export_corruption_rejected(tmp_path):
    s,h,b,e=history_fixture(tmp_path)
    append(s,e,h)
    path=tmp_path/"export.json"
    s.export("main",path)
    bundle=decode(path.read_bytes())
    bundle["episodes"][0]["body"]["episode"]["summary"]="tampered"
    with pytest.raises(AetherError,match="corrupt"):
        verify_bundle(bundle)


def test_possession_requires_previous_holder_and_present_actor():
    g=genesis()
    b=snapshot(g)
    e=first(g)
    e["scenes"][0]["events"][0]["preconditions"]=[]
    with pytest.raises(AetherError,match="POSSESSION_PRECONDITION"):
        project(g,b,e)
    e=first(g)
    e["scenes"][0]["events"][0]["effects"][0]["value"]="sam"
    with pytest.raises(AetherError,match="POSSESSION_ABSENT"):
        project(g,b,e)


def test_independent_possession_oracle():
    # Separate tiny reference: one physical object, two values, no implementation
    # state projection helper. Generate deterministic transfer traces, compare
    # with a separately maintained expected holder after every episode.
    rng=random.Random(137)
    g=genesis()
    state=snapshot(g)
    holder=None
    for i in range(40):
        target=rng.choice([None,"mia"])
        start=10*i
        change=event(f"transfer-{i}",start+1,[row("key","holder",holder)],
                     [row("key","holder",target)])
        episode=ep(f"episode-{i}",state,[scene(f"scene-{i}",start,start+10,0,10,intro=i==0,events=[change])])
        mutant=copy.deepcopy(episode)
        mutant["scenes"][0]["events"][0]["preconditions"][0]["value"]="mia" if holder is None else None
        with pytest.raises(AetherError,match="PRECONDITION_FAILED"):
            project(g,state,mutant)
        state=project(g,state,episode)["snapshot"]
        holder=target
        actual=[x["value"] for x in state["state"] if x["subject"]=="key" and x["attribute"]=="holder"]
        assert actual==[holder]
        assert state["through_tick"]==start+10
