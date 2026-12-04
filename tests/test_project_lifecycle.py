import json
import os
from pathlib import Path
import subprocess
import sys
import copy
import pytest

from aethercartoon.config import AetherError
from aethercartoon.project_store import ProjectStore
from aethercartoon.project_schema import Artifact, sha
from aethercartoon import project_jobs as J, project_migration as M
from test_project_state import brief

ROOT=Path(__file__).resolve().parents[1]
E="1"*64


def setup(tmp_path):
    p=ProjectStore.init(tmp_path/"p","demo")
    a=brief()
    h=p.commit([a],None)
    return p,h,Artifact.parse(a).sha256


def test_run_lifecycle_and_idempotency(tmp_path):
    p,h,a=setup(tmp_path)
    r=J.create(p,"run-a","episode-a",h,a,"v1")
    assert r["state"]=="DRAFT"
    assert J.create(p,"run-a","episode-a",h,a,"v1")==r
    first=J.advance(p,"run-a",0,"PLANNED","op-a",E)
    assert J.advance(p,"run-a",0,"PLANNED","op-a",E)==first
    with pytest.raises(AetherError,match="idempotency"):
        J.advance(p,"run-a",0,"PLANNED","op-a","2"*64)
    J.advance(p,"run-a",1,"VALIDATED","op-b",E)
    with pytest.raises(AetherError,match="approval"):
        J.advance(p,"run-a",2,"APPROVED","op-c",E)
    p.approve(h,a,"v1","owner","accepted")
    for seq,target,op in [(2,"APPROVED","op-c"),(3,"QUEUED","op-d"),(4,"RENDERING","op-e")]:
        J.advance(p,"run-a",seq,target,op,E)
    with pytest.raises(AetherError,match="verification"):
        J.advance(p,"run-a",5,"MEDIA_VERIFIED","op-f",E)
    # Narrow unit test of the callback contract only; not a media acceptance test.
    J.advance(p,"run-a",5,"MEDIA_VERIFIED","op-f",E,media_verifier=lambda r:E)
    J.advance(p,"run-a",6,"COMPLETE","op-g",E)
    assert p.validate()["run_steps"]==7
    assert J.inspect(p)["runs"][0]["state"]=="COMPLETE"
    with pytest.raises(AetherError):
        J.advance(p,"run-a",7,"CANCELLED","op-h",E)
    p.export(tmp_path/"bundle.json",{})
    q=ProjectStore.import_bundle(tmp_path/"bundle.json",tmp_path/"q")
    assert J.inspect(q)==J.inspect(p)
    q.export(tmp_path/"again.json",{})
    assert (tmp_path/"bundle.json").read_bytes()==(tmp_path/"again.json").read_bytes()


def test_stale_run_and_ledger_tamper(tmp_path):
    p,h,a=setup(tmp_path)
    J.create(p,"run-a","episode-a",h,a,"v1")
    p.commit([brief(2)],h)
    with pytest.raises(AetherError,match="stale"):
        J.advance(p,"run-a",0,"PLANNED","op-a",E)
    J.advance(p,"run-a",0,"CANCELLED","op-a",E)
    p.export(tmp_path/"bundle.json",{})
    v=json.loads((tmp_path/"bundle.json").read_bytes())
    v["runs"][0]["state"]="COMPLETE"
    (tmp_path/"bad.json").write_text(json.dumps(v),encoding="utf-8")
    with pytest.raises(AetherError,match="ledger"):
        ProjectStore.import_bundle(tmp_path/"bad.json",tmp_path/"q")
    assert not (tmp_path/"q").exists()


def test_migration_preserves_exact_source(tmp_path):
    source=ROOT/"examples/films/hello.screenplay.json"
    original=source.read_bytes()
    target=tmp_path/"migrated.json"
    M.migrate(source,target,"demo","hello",1)
    M.restore(target,tmp_path/"original.json")
    assert (tmp_path/"original.json").read_bytes()==original
    assert source.read_bytes()==original
    with pytest.raises(AetherError):
        M.migrate(source,target,"demo","hello",1)


def test_cli_subprocess_round_trip_and_crash(tmp_path):
    project=tmp_path/"p"
    def cli(*args):
        return subprocess.run([sys.executable,"-m","aethercartoon","project",*map(str,args)],
                              cwd=ROOT,check=True,capture_output=True,text=True)
    cli("init",project,"--id","demo")
    artifact=tmp_path/"brief.json"
    artifact.write_text(json.dumps(brief()),encoding="utf-8")
    # Real process death after immutable object write, before SQLite commit.
    code="from pathlib import Path; import os,json,sys; from aethercartoon.project_store import ProjectStore; p=ProjectStore(sys.argv[1]); p._event=lambda *args: os._exit(73); p.commit([json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))],None)"
    child=subprocess.run([sys.executable,"-c",code,str(project),str(artifact)],cwd=ROOT)
    assert child.returncode==73
    p=ProjectStore(project)
    assert p.inspect()["head"] is None
    assert len(p.validate()["orphans"])==1
    cli("commit",project,artifact,"--expected-head","none")
    assert p.validate()["orphans"]==[]
    cli("export",project,tmp_path/"bundle.json")
    cli("import",tmp_path/"q",tmp_path/"bundle.json")
    assert ProjectStore(tmp_path/"q").inspect()==p.inspect()


@pytest.mark.parametrize("value", [[],{},True,None,["manual"]])
def test_bad_mode_types(value):
    a=brief()
    a["data"]["provider_policy"]["mode"]=value
    with pytest.raises(AetherError):
        Artifact.parse(a)


def test_legacy_bundle_preserved(tmp_path):
    p,h,a=setup(tmp_path)
    p.export(tmp_path/"bundle.json",{})
    v=json.loads((tmp_path/"bundle.json").read_bytes())
    for k in ("runs","run_steps","events"):
        v.pop(k)
    legacy=tmp_path/"legacy.json"
    legacy.write_text(json.dumps(v,indent=2),encoding="utf-8")
    q=ProjectStore.import_bundle(legacy,tmp_path/"q")
    assert (q.root/"import-original.json").read_bytes()==legacy.read_bytes()
    assert q.inspect()==p.inspect()


@pytest.mark.parametrize("ref", ["../outside.png","C:/secret.png","//host/a.png","assets\\a.png","assets/CON.png","assets/x.png ","https://host/a.png","assets/x.svg","assets/x.exe","assets/../a.png"])
def test_project_screenplay_rejects_unsafe_asset_refs(ref):
    a=brief()
    document=json.loads((ROOT/"examples/films/hello.screenplay.json").read_bytes())
    document["scenes"][0]["background"]={"image":ref}
    a.update(kind="screenplay",id="screenplay",data={"document":document,"compiler_version":"test"})
    with pytest.raises(AetherError):
        Artifact.parse(a)


def test_portable_screenplay_asset_syntax():
    a=brief()
    document=json.loads((ROOT/"examples/films/hello.screenplay.json").read_bytes())
    document["scenes"][0]["background"]={"image":"assets/park.png"}
    a.update(kind="screenplay",id="screenplay",data={"document":document,"compiler_version":"test"})
    Artifact.parse(a)


def test_imported_history_cannot_resume(tmp_path):
    p,h,a=setup(tmp_path)
    J.create(p,"run-a","episode-a",h,a,"v1")
    p.export(tmp_path/"bundle.json",{})
    q=ProjectStore.import_bundle(tmp_path/"bundle.json",tmp_path/"q")
    with pytest.raises(AetherError,match="historical"):
        J.advance(q,"run-a",0,"PLANNED","op-a",E)
    with pytest.raises(AetherError,match="historical"):
        J.create(q,"run-b","episode-a",h,a,"v1")
    b=brief(2)
    h2=q.commit([b],h)
    assert J.create(q,"run-b","episode-a",h2,Artifact.parse(b).sha256,"v1")["state"]=="DRAFT"
