import copy
import io
import wave
import pytest
from aethercartoon.config import AetherError
from aethercartoon.narrative_planner import make_plan,template_draft
from aethercartoon.narrative_review import StageCache,revise,prepare_commit,wav_measurement
from aethercartoon.project_store import ProjectStore
from aethercartoon.project_schema import canonical,decode,sha
from test_narrative_planner import fixture


def test_checkpoint_resume_and_corruption(tmp_path):
    b,c,t=fixture()
    p=template_draft(b,c,t)
    cache=StageCache(tmp_path/"stages",sha(canonical(t)))
    result=make_plan(b,c,p,run_id="run-a",checkpoint=cache)
    p.generate_structured=lambda *a,**k:pytest.fail("checkpoint did not resume")
    assert make_plan(b,c,p,run_id="run-a",checkpoint=StageCache(cache.root,sha(canonical(t))))==result
    with pytest.raises(AetherError,match="changed"):
        make_plan(b,c,p,run_id="run-a",checkpoint=StageCache(cache.root,"1"*64))
    files=list(cache.root.glob("*.json"))
    stage=next(x for x in files if x.name!="manifest.json")
    value=decode(stage.read_bytes())
    value["value_sha256"]="0"*64
    stage.write_bytes(canonical(value))
    with pytest.raises(AetherError,match="corrupt"):
        make_plan(b,c,p,run_id="run-a",checkpoint=StageCache(cache.root,sha(canonical(t))))


def test_manual_supersession_and_commit(tmp_path):
    b,c,t=fixture()
    p=ProjectStore.init(tmp_path/"project",b["project_id"])
    initial=p.commit([b],None)
    prior=make_plan(b,c,template_draft(b,c,t),run_id="run-a")
    edited=copy.deepcopy(t)
    edited["scenes"][0]["dialogue"][0]["text"]="The answer is ours today."
    revised=revise(prior.raw,prior.sha256,b,c,edited,run_id="run-b")
    assert decode(revised.raw)["supersedes_sha256"]==prior.sha256
    with pytest.raises(AetherError,match="changed"):
        revise(prior.raw,"0"*64,b,c,edited,run_id="run-b")
    with pytest.raises(AetherError,match="reproduce"):
        prepare_commit(revised.raw,revised.sha256,b,c,t,run_id="run-b",store=p,expected_head=initial)
    head=prepare_commit(revised.raw,revised.sha256,b,c,edited,run_id="run-b",store=p,expected_head=initial)
    assert head!=initial
    assert p.inspect()["revision"]["number"]==2
    assert p.inspect()["approvals"]==[]
    with pytest.raises(AetherError,match="stale"):
        prepare_commit(revised.raw,revised.sha256,b,c,edited,run_id="run-b",store=p,expected_head=initial)


@pytest.mark.parametrize("measured_seconds",[1,2])
def test_local_wav_measurement(measured_seconds):
    f=io.BytesIO()
    with wave.open(f,"wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0"*16000*measured_seconds)
    value=wav_measurement("voice-a","en","One two three four",f.getvalue())
    assert value["profile"]["seconds"]==measured_seconds
    assert value["profile"]["words"]==4
    assert value["profile"]["evidence_sha256"]==sha(canonical(value["evidence"]))
    with pytest.raises(AetherError):
        wav_measurement("voice-a","en","One two",f.getvalue()[:-100])


def test_run_operation_identity_separate():
    b,c,t=fixture()
    p=template_draft(b,c,t)
    old=p.generate_structured
    ops=[]
    def record(req,*args,**kwargs):
        ops.append(req.operation)
        return old(req,*args,**kwargs)
    p.generate_structured=record
    make_plan(b,c,p,run_id="run-a")
    make_plan(b,c,p,run_id="run-b")
    assert len(ops)==6 and len(set(ops))==6


def test_repair_not_available_offline():
    b,c,t=fixture()
    with pytest.raises(AetherError,match="REPAIR_POLICY"):
        make_plan(b,c,template_draft(b,c,t),run_id="run-a",repair_attempts=1)


def test_duration_mismatch_cannot_commit(tmp_path):
    b,c,t=fixture()
    b["data"]["duration_seconds"]=[8,10]
    p=ProjectStore.init(tmp_path/"project",b["project_id"])
    head=p.commit([b],None)
    proposal=make_plan(b,c,template_draft(b,c,t),run_id="run-a")
    with pytest.raises(AetherError,match="duration mismatch"):
        prepare_commit(proposal.raw,proposal.sha256,b,c,t,run_id="run-a",store=p,expected_head=head)
    assert p.inspect()["head"]==head
