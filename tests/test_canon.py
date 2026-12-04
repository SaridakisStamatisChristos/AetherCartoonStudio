import copy
import pytest
from aethercartoon.config import AetherError
from aethercartoon.canon import snapshot,project,diff,context_slice,UNKNOWN
from aethercartoon.series_store import Series
from aethercartoon.project_schema import canonical,sha,decode


def row(subject,attribute,value,claim="objective",actor=None):
    return dict(subject=subject,attribute=attribute,value=value,claim=claim,actor=actor)


def genesis():
    entities=[]
    for i,kind in (("mia","character"),("sam","character"),("park","place"),("house","place"),("key","object"),("secret-fact","fact"),("thread","thread")):
        entities.append(dict(id=i,kind=kind,name=i,identity_sha256="a"*64,voice="af_heart" if i=="mia" else None))
    return dict(schema_version=1,series_id="series-a",ticks_per_second=1,entities=entities,
                initial_state=[row("mia","location","park"),row("sam","location","house"),row("key","holder",None),
                               row("secret-fact","truth",True),row("thread","status","open")],
                travel_rules=[dict(origin="park",destination="house",min_ticks=10)])


def scene(i,start,end,ps,pe,who="mia",loc="park",intro=False,events=None,claims=None):
    return dict(id=i,story_start=start,story_end=end,presentation_start=ps,presentation_end=pe,
                location=loc,cast=[who],introductions=[who] if intro else [],
                appearances=[dict(id=who,identity_sha256="a"*64,voice="af_heart" if who=="mia" else None)],
                claims=claims or [],events=events or [])


def event(i,at,pre,effect):
    return dict(id=i,tick=at,preconditions=pre,effects=effect)


def ep(i,base,scenes):
    return dict(id=i,prior_sha256=sha(canonical(base)),scenes=scenes,summary="Reviewed episode "+i)


def first(g):
    return ep("ep-one",snapshot(g),[scene("one",0,10,0,10,intro=True,events=[
        event("pick-up",1,[row("key","holder",None)],[row("key","holder","mia")]),
        event("learn",2,[],[row("secret-fact","truth",True,"belief","mia")])])])


def append(s,episode,head=None,branch="main"):
    return s.append(branch,episode,head,sha(canonical(episode)),"owner","reviewed fixture")


def test_three_episodes_and_fork(tmp_path):
    g=genesis()
    s=Series.init(tmp_path/"series",g)
    h1=append(s,first(g))
    b1=s.inspect()["snapshot"]
    e2=ep("ep-two",b1,[scene("two",10,20,0,10,events=[
        event("costume-change",11,[],[row("mia","costume","coat")])],claims=[
            dict(speaker="mia",fact="secret-fact",value=True,kind="belief")])])
    h2=append(s,e2,h1)
    b2=s.inspect()["snapshot"]
    e3=ep("ep-three",b2,[scene("three",20,30,0,10,events=[
        event("drop",21,[row("key","holder","mia")],[row("key","holder",None)])])])
    h3=append(s,e3,h2)
    original=s.inspect()
    assert original["head"]==h3
    assert [x["id"] for x in original["episodes"]]==["ep-one","ep-two","ep-three"]
    info=s.fork("main","retcon",h3,h1,"alternate costume")
    assert [x["id"] for x in info["affected"]]==["ep-two","ep-three"]
    e2["scenes"][0]["events"][0]["effects"][0]["value"]="hat"
    alt=append(s,e2,h1,"retcon")
    assert alt!=h2 and s.inspect()==original
    assert s.inspect("retcon")["head"]==alt
    with pytest.raises(AetherError,match="stale"):
        append(s,e3,h2)
    out=tmp_path/"canon.json"
    assert s.export("main",out)==sha(out.read_bytes())
    assert decode(out.read_bytes())["head"]==h3


def test_flashback_and_simultaneous_scenes():
    g=genesis()
    b=snapshot(g)
    # Story-time first scene is presented after the later scene.
    e=ep("ep-one",b,[
        scene("later",10,20,0,10,events=[event("learn",11,[],[row("secret-fact","truth",True,"belief","mia")])]),
        scene("earlier",0,10,10,20,intro=True,events=[event("pick",1,[row("key","holder",None)],[row("key","holder","mia")])]),
        scene("parallel",0,10,20,30,who="sam",loc="house",intro=True)])
    result=project(g,b,e)
    assert result["snapshot"]["introduced"]==["mia","sam"]
    assert result["snapshot"]["through_tick"]==20
    assert project(g,b,copy.deepcopy(e))==result
    assert b==snapshot(g)


@pytest.mark.parametrize("mutate,code",[
    (lambda e:e["scenes"][0].update(introductions=[]),"MISSING_INTRODUCTION"),
    (lambda e:e["scenes"][0]["appearances"][0].update(voice="other"),"IDENTITY_DRIFT"),
    (lambda e:e["scenes"][0]["events"][0]["preconditions"][0].update(value="mia"),"PRECONDITION_FAILED"),
    (lambda e:e["scenes"][0]["events"][0]["preconditions"][0].update(value="sam"),"POSSESSION_ABSENT"),
    (lambda e:e["scenes"][0]["events"][1].update(id="pick-up"),"duplicate ID"),
    (lambda e:e["scenes"][0].update(cast=["unknown"]),"INTRODUCTION"),
    (lambda e:e.update(prior_sha256="0"*64),"STALE_EPISODE"),
    (lambda e:e["scenes"][0].update(claims=[dict(speaker="mia",fact="secret-fact",value=True,kind="belief")]),"UNKNOWN_FACT"),
    (lambda e:e["scenes"][0]["events"][0].update(tick=10),"EVENT_TIME"),
])
def test_planted_contradictions(mutate,code):
    g=genesis()
    b=snapshot(g)
    e=first(g)
    mutate(e)
    with pytest.raises(AetherError,match=code):
        project(g,b,e)
    assert b==snapshot(g)


def test_narrator_claim_does_not_change_truth():
    g=genesis()
    b=snapshot(g)
    e=first(g)
    e["scenes"][0]["claims"]=[dict(speaker=None,fact="secret-fact",value=False,kind="narrator")]
    r=project(g,b,e)
    assert any(w["code"]=="UNRELIABLE_NARRATOR" for w in r["warnings"])
    assert any(w["code"]=="UNRESOLVED_THREAD" for w in r["warnings"])
    assert row("secret-fact","truth",True) in r["snapshot"]["state"]


def test_simultaneous_writes_rejected():
    g=genesis()
    e=first(g)
    e["scenes"].append(scene("parallel",0,10,10,20,who="sam",loc="house",intro=True,
          events=[event("other-pick",1,[row("key","holder",None)],[row("key","holder","sam")])]))
    with pytest.raises(AetherError,match="SIMULTANEOUS_WRITE"):
        project(g,snapshot(g),e)


def test_impossible_travel():
    g=genesis()
    e=first(g)
    e["scenes"][0]["events"].append(event("move",9,[],[row("mia","location","house")]))
    e["scenes"].append(scene("next",11,20,10,20,loc="house"))
    with pytest.raises(AetherError,match="IMPOSSIBLE_TRAVEL"):
        project(g,snapshot(g),e)


def test_interrupted_publish_preserves_accepted(tmp_path,monkeypatch):
    s=Series.init(tmp_path/"series",genesis())
    before=s.inspect()
    def crash(*a):
        raise RuntimeError("interrupted before pointer")
    monkeypatch.setattr(s,"_publish",crash)
    with pytest.raises(RuntimeError):
        append(s,first(s.genesis))
    assert Series(s.root).inspect()==before
    with s.tx(False) as db:
        assert db.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]==0


def test_context_exact_join_and_diff():
    g=genesis()
    b=snapshot(g)
    current=project(g,b,first(g))["snapshot"]
    selected=context_slice(g,current,cast=["mia"],locations=["park"],facts=[],objects=["key"],summary="A key was found.")
    assert {e["id"] for e in selected["entities"]}=={"mia","park","key"}
    assert all(r["subject"]!="secret-fact" for r in selected["state"])
    assert selected["summary_source_sha256"]==sha(canonical(current))
    assert any(r["key"][-1]=="holder" and r["after"]=="mia" for r in diff(b,current))
