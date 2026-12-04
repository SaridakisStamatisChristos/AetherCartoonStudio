"""C4 exact immutable C1 project receipt linkage."""
import copy
import pytest
from aethercartoon.config import AetherError
from aethercartoon.project_store import ProjectStore
from aethercartoon.project_schema import Artifact,canonical,sha,decode
from aethercartoon.canon_project import build_link,check_link
from aethercartoon.canon_history import verify_bundle
from aethercartoon.series_store import Series
from test_canon import genesis,first


def setup(tmp_path):
    p=ProjectStore.init(tmp_path/"project","demo")
    s=Series.init(tmp_path/"series",genesis())
    e=first(s.genesis)
    common={"schema_version":1,"project_id":"demo","revision":1}
    outline=dict(common,kind="outline",id="ep-one",data={"acts":[],"beats":[],
           "scenes":[{"id":"ep-one-scene","goal":"Find the key","depends_on":[],"estimated_seconds":10}]})
    plan=dict(common,kind="scene-plan",id="ep-one-scene",data={"location_id":"park","story_time":0,
         "cast":["mia"],"beats":[],"dialogue":[],"actions":[],"shots":[],"entering_state":{},
         "exiting_state":{},"estimated_seconds":10,"asset_refs":[]})
    h=p.commit([outline,plan],None)
    e["project_link"]=build_link(p,h,"ep-one",{"one":"ep-one-scene"})
    return p,s,e,h,plan


def append(s,p,e):
    return s.append("main",e,None,sha(canonical(e)),"owner","reviewed plan",project_store=p)


def test_linked_episode_preserves_project_and_export(tmp_path):
    p,s,e,h,plan=setup(tmp_path)
    before=p.inspect()
    key=append(s,p,e)
    assert p.inspect()==before
    assert s.inspect()["head"]==key
    plan["revision"]=2
    plan["data"]["estimated_seconds"]=12
    p.commit([plan],h)
    # Accepted series episode continues to bind the old immutable project plan.
    assert s.inspect()["head"]==key
    path=tmp_path/"export.json"
    s.export("main",path)
    assert verify_bundle(decode(path.read_bytes()))["head"]==key


def test_link_requires_local_source(tmp_path):
    p,s,e,h,plan=setup(tmp_path)
    with pytest.raises(AetherError,match="PLAN_LOCAL_SOURCE_REQUIRED"):
        s.append("main",e,None,sha(canonical(e)),"owner","review")
    assert s.inspect()["head"] is None


@pytest.mark.parametrize("mutate,code",[
    (lambda e:e["project_link"]["revision"].update(number=2),"PLAN_REVISION_DIGEST"),
    (lambda e:e["project_link"]["plans"]["ep-one-scene"]["data"].update(estimated_seconds=11),"PLAN_ARTIFACT_DIGEST"),
    (lambda e:e["project_link"]["scene_map"].clear(),"PLAN_SCENE_COVERAGE"),
    (lambda e:e["scenes"][0].update(location="house"),"PLAN_SCENE_CONTINUITY"),
])
def test_bad_link_rejected(tmp_path,mutate,code):
    p,s,e,h,plan=setup(tmp_path)
    before=s.inspect()
    mutate(e)
    with pytest.raises(AetherError,match=code):
        check_link(e["project_link"],e)
    with pytest.raises(AetherError,match=code):
        append(s,p,e)
    assert s.inspect()==before


def test_bible_revision_preserves_exact_accepted_state(tmp_path):
    p,s,e,h,plan=setup(tmp_path)
    key=append(s,p,e)
    bible=s.bible("main","demo",2,"series-bible")
    a=Artifact.parse(bible)
    assert a.kind=="bible"
    ext=bible["extensions"]["canon"]
    assert ext["series_head"]==key
    assert ext["snapshot_sha256"]==s.inspect()["snapshot_sha256"]
    assert ext["snapshot"]==s.inspect()["snapshot"]
    new=p.commit([bible],h)
    assert p.inspect()["revision"]["artifacts"]["bible:series-bible"]==a.sha256
    assert new!=h
    assert s.inspect()["head"]==key
