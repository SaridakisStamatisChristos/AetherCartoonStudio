"""C3 local trusted stage checkpoints, manual revisions, and WAV evidence.

No network, no renderer, no automatic approval. A checkpoint is local resumable
data, not a proof of provider identity or media correctness.
"""
from __future__ import annotations
from pathlib import Path
import copy
import io
import wave
from dataclasses import asdict

from .config import AetherError
from .project_schema import canonical, decode, sha, digest, ident, MAX_BYTES, Artifact
from .project_store import read_limited, write_new
from .creative_provider import accepted, MAX_REPLY
from . import schema as S


class StageCache:
    def __init__(self,root,source_sha256):
        self.root=Path(root).absolute()
        digest(source_sha256,"checkpoint source")
        self.source=source_sha256
        if self.root.is_symlink():
            raise AetherError("unsafe checkpoint root")
        self.root.mkdir(exist_ok=True)
        if not self.root.is_dir():
            raise AetherError("checkpoint root must be a directory")
        self.manifest=None

    def bind(self,identity):
        manifest=canonical({"schema_version":1,"identity":identity,"source_sha256":self.source})
        path=self.root/"manifest.json"
        if path.exists() or path.is_symlink():
            if read_limited(path,MAX_BYTES)!=manifest:
                raise AetherError("checkpoint context or input changed; use a new directory")
        else:
            write_new(path,manifest)
        self.manifest=sha(manifest)

    def get(self,key,schema,semantic):
        digest(key,"stage key")
        if self.manifest is None:
            raise AetherError("checkpoint not bound")
        p=self.root/(key+".json")
        if not p.exists() and not p.is_symlink():
            return None
        raw=read_limited(p,MAX_BYTES)
        row=decode(raw)
        S.obj(row,"checkpoint",allowed={"manifest","request","value","value_sha256"},required={"manifest","request","value","value_sha256"})
        encoded=canonical(row["value"],MAX_REPLY)
        if canonical(row)!=raw or row["manifest"]!=self.manifest or row["request"]!=key or row["value_sha256"]!=sha(encoded):
            raise AetherError("corrupt stage checkpoint")
        return decode(accepted(encoded,schema,semantic),MAX_REPLY)

    def put(self,key,value,schema,semantic):
        digest(key,"stage key")
        if self.manifest is None:
            raise AetherError("checkpoint not bound")
        raw=accepted(canonical(value,MAX_REPLY),schema,semantic)
        write_new(self.root/(key+".json"),canonical({"manifest":self.manifest,"request":key,
                  "value":decode(raw,MAX_REPLY),"value_sha256":sha(raw)}))


def revise(prior_raw,expected_sha256,brief,context,authored,*,run_id):
    """Produce a separate manual supersession, never mutate an accepted artifact.

    The original plan must match the exact expected bytes and input identities.
    Revalidate every edited scene through the same planner; no constraint override.
    """
    from .narrative_planner import make_plan,template_draft,Plan
    digest(expected_sha256,"expected prior digest")
    if sha(prior_raw)!=expected_sha256:
        raise AetherError("prior proposal changed")
    old=decode(prior_raw)
    if not isinstance(old,dict) or old.get("schema_version")!=1 or old.get("brief_sha256")!=Artifact.parse(brief).sha256 or old.get("context_sha256")!=sha(canonical(context)):
        raise AetherError("prior proposal inputs differ; explicit new brief/context required")
    plan=make_plan(brief,context,template_draft(brief,context,authored),run_id=run_id,authored_review=True)
    body=decode(plan.raw)
    body["supersedes_sha256"]=expected_sha256
    body["quality"]="UNREVIEWED"
    raw=canonical(body)
    return Plan(body["status"],raw,sha(raw))


def prepare_commit(proposal_raw,expected_sha256,brief,context,authored,*,run_id,store,expected_head):
    """Manual review preparation, not approval: rederive content and CAS commit.

    A human explicitly selects an authored proposal. Rebuild under exact brief
    and context, reject duration mismatch and differing artifacts, then assign
    the next revision number. C1 approval remains a separate explicit action.
    """
    from .narrative_planner import make_plan,template_draft
    if sha(proposal_raw)!=digest(expected_sha256,"proposal digest"):
        raise AetherError("proposal digest mismatch")
    old=decode(proposal_raw)
    current=store.inspect()
    if current["head"]!=expected_head or current["revision"] is None:
        raise AetherError("stale or absent project revision")
    a=Artifact.parse(brief)
    if a.project_id!=store.project_id or a.sha256 not in current["revision"]["artifacts"].values():
        raise AetherError("exact brief must be committed at current revision")
    rebuilt=decode(make_plan(brief,context,template_draft(brief,context,authored),run_id=run_id,authored_review=True).raw)
    if not isinstance(old,dict) or old.get("brief_sha256")!=rebuilt["brief_sha256"] or old.get("context_sha256")!=rebuilt["context_sha256"] or old.get("artifacts")!=rebuilt["artifacts"]:
        raise AetherError("manual reviewed source does not reproduce proposal")
    if rebuilt["status"]!="REVIEW_REQUIRED":
        raise AetherError("resolve duration mismatch before committing")
    # Old scene objects remain immutable, but C1 cannot delete artifact IDs.
    # Reject a changed active scene set until C4 defines episode-scoped supersession.
    previous_scenes={k for k in current["revision"]["artifacts"] if k.startswith("scene-plan:")}
    proposed_scenes={"scene-plan:"+x["id"] for x in rebuilt["artifacts"] if x["kind"]=="scene-plan"}
    if previous_scenes and not previous_scenes<=proposed_scenes:
        raise AetherError("removed scene requires explicit episode supersession (C4)")
    revision=current["revision"]["number"]+1
    artifacts=copy.deepcopy(rebuilt["artifacts"])
    for item in artifacts:
        item["revision"]=revision
        item["extensions"]["narrative"]["reviewed_proposal_sha256"]=expected_sha256
    return store.commit(artifacts,expected_head)


def wav_measurement(voice,language,transcript,wav_raw):
    """Measure a caller-provided PCM WAV, not assert that Kokoro produced it.

    Evidence binds the exact transcript and WAV bytes. The local A provenance
    still needs to be verified before treating this as a measured engine profile.
    """
    ident(voice,"voice")
    S.string(language,"language",min_len=1,max_len=32)
    S.string(transcript,"transcript",min_len=1,max_len=16000)
    if not isinstance(wav_raw,bytes) or len(wav_raw)>64*1024*1024:
        raise AetherError("WAV input exceeds limit")
    try:
        with wave.open(io.BytesIO(wav_raw),"rb") as w:
            frames,rate,channels,width=w.getnframes(),w.getframerate(),w.getnchannels(),w.getsampwidth()
            if frames<=0 or not 8000<=rate<=192000 or channels not in (1,2) or width not in (1,2,3,4):
                raise AetherError("unsupported PCM WAV")
            if len(w.readframes(frames))!=frames*channels*width:
                raise AetherError("truncated PCM WAV")
    except (wave.Error,EOFError) as e:
        raise AetherError("invalid PCM WAV") from e
    words=len(transcript.split())
    duration=frames/rate
    if words<=0 or not 0.1<=words/duration<=20:
        raise AetherError("invalid voice measurement rate")
    evidence={"voice":voice,"language":language,"transcript_sha256":sha(transcript.encode("utf-8")),
              "wav_sha256":sha(wav_raw),"frames":frames,"sample_rate":rate,"channels":channels,"sample_width":width,
              "provenance":"caller-supplied PCM; engine identity unverified"}
    return {"profile":{"id":voice,"language":language,"words":words,"seconds":duration,
                       "evidence_sha256":sha(canonical(evidence))},"evidence":evidence}
