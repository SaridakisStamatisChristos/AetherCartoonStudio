import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3

import pytest

from aethercartoon.config import AetherError
from aethercartoon.project_schema import Artifact, decode, canonical, transition
from aethercartoon.project_store import ProjectStore
from aethercartoon import project_store as PS


def brief(revision=1, project="demo"):
    return {"schema_version":1,"kind":"brief","project_id":project,"id":"brief","revision":revision,
            "data":{"concept":"A lost kite — Ελληνικά","genre":"adventure","audience":"family","language":"en",
                    "duration_seconds":[10,20],"aspect":[16,9],"fps":24,"style":"cartoon","constraints":[],"sources":[],
                    "mode":"manual","provider_policy":{"mode":"manual","allow_external":False,"allow_billable":False}},
            "extensions":{"example":{"opaque":True}}}


def test_canonical_extension_and_identity():
    a = Artifact.parse(brief())
    assert Artifact.parse(decode(a.raw)) == a
    assert decode(a.raw)["extensions"] == brief()["extensions"]
    assert a.raw == canonical(dict(reversed(list(brief().items()))))


@pytest.mark.parametrize("mutate", [
    lambda a:a.update(schema_version=True), lambda a:a.update(schema_version=2),
    lambda a:a.update(id="../bad"), lambda a:a.update(id="con"), lambda a:a.update(id="Mia"),
    lambda a:a.update(unknown=True), lambda a:a.update(revision=True),
    lambda a:a["data"].update(fps=True), lambda a:a["data"].update(duration_seconds=[20,10]),
    lambda a:a["data"].update(duration_seconds=[1,float("inf")]),
    lambda a:a["data"].update(concept="\ud800"), lambda a:a["extensions"].update(api_key="sentinel"),
    lambda a:a["data"]["provider_policy"].update(allow_external=True),
])
def test_bad_artifact(mutate):
    a=brief()
    mutate(a)
    with pytest.raises(AetherError):
        Artifact.parse(a)


@pytest.mark.parametrize("raw", [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}', b'\xff', b'['*2000])
def test_bad_ingress(raw):
    with pytest.raises(AetherError):
        decode(raw)


def test_graph_rejects_cycle_and_missing():
    a=brief()
    a.update(kind="outline", id="outline", data={"acts":[],"beats":[],"scenes":[
        {"id":"a","goal":"goal","depends_on":["b"],"estimated_seconds":2},
        {"id":"b","goal":"goal","depends_on":["a"],"estimated_seconds":2}]})
    with pytest.raises(AetherError,match="cyclic"):
        Artifact.parse(a)
    a["data"]["scenes"][1]["depends_on"]=[]
    Artifact.parse(a)
    a["data"]["scenes"][1]["depends_on"]=["c"]
    with pytest.raises(AetherError,match="unknown dependency"):
        Artifact.parse(a)


def test_round_trip_and_stale_approval(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    a=brief()
    h=p.commit([a],None)
    art=Artifact.parse(a)
    approval=p.approve(h,art.sha256,"policy","owner","good")
    assert p.approve(h,art.sha256,"policy","owner","good")==approval
    with pytest.raises(AetherError):
        p.approve(h,art.sha256,"policy","owner","different")
    a2=brief(2)
    a2["data"]["concept"]="new"
    h2=p.commit([a2],h)
    with pytest.raises(AetherError,match="stale"):
        p.approve(h,art.sha256,"other","owner","good")
    assert p.inspect()["approvals"]==[]
    path=tmp_path/"export.json"
    p.export(path,{"character":"pin"})
    q=ProjectStore.import_bundle(path,tmp_path/"q")
    assert q.inspect()==p.inspect()
    assert q.validate()==p.validate()
    assert h2==q.inspect()["head"]
    q.export(tmp_path/"export2.json",{"character":"pin"})
    assert path.read_bytes()==(tmp_path/"export2.json").read_bytes()
    with pytest.raises(FileExistsError):
        ProjectStore.import_bundle(path,tmp_path/"q")


def test_concurrent_revision_cas(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    first=p.commit([brief()],None)
    def write(i):
        a=brief(2)
        a["data"]["concept"]=str(i)
        try:
            return p.commit([a],first)
        except AetherError:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(write,range(8)))
    assert sum(x is not None for x in results)==1
    assert p.validate()["revisions"]==2


def test_concurrent_approval(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    a=brief()
    h=p.commit([a],None)
    artifact=Artifact.parse(a).sha256
    def write(i):
        try:
            return p.approve(h,artifact,"policy","owner",str(i))
        except AetherError:
            return None
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(x is not None for x in pool.map(write,range(6)))==1
    assert p.validate()["approvals"]==1


def test_fault_before_pointer_and_corruption(tmp_path,monkeypatch):
    p=ProjectStore.init(tmp_path/"p","demo")
    a=brief()
    real=p._event
    def fail(*args):
        raise RuntimeError("injected crash after object before pointer")
    monkeypatch.setattr(p,"_event",fail)
    with pytest.raises(RuntimeError):
        p.commit([a],None)
    assert p.inspect()["head"] is None
    assert p.validate()["orphans"]==[Artifact.parse(a).sha256]
    monkeypatch.setattr(p,"_event",real)
    p.commit([a],None)
    assert p.validate()["orphans"]==[]
    (p.objects/Artifact.parse(a).sha256).write_bytes(b"corrupt")
    with pytest.raises(AetherError,match="corrupt"):
        p.validate()


def test_import_rejects_mutation_before_creating_root(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    a=brief()
    p.commit([a],None)
    path=tmp_path/"export"
    p.export(path,{})
    b=json.loads(path.read_bytes())
    b["objects"][Artifact.parse(a).sha256]["data"]["concept"]="altered"
    path.write_text(json.dumps(b),encoding="utf-8")
    with pytest.raises(AetherError):
        ProjectStore.import_bundle(path,tmp_path/"q")
    assert not (tmp_path/"q").exists()


def test_illegal_state_transitions():
    assert transition("DRAFT","PLANNED")=="PLANNED"
    assert transition("QUEUED","CANCELLED")=="CANCELLED"
    for a,b in [("DRAFT","COMPLETE"),("FAILED","RENDERING"),("COMPLETE","DRAFT")]:
        with pytest.raises(AetherError):
            transition(a,b)
