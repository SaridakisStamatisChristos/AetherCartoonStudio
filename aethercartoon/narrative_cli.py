"""Local C3 CLI. Explicit owner-authored input; never renders or commits."""
from __future__ import annotations
import json
from pathlib import Path
from .config import AetherError
from .project_schema import decode,canonical,sha,MAX_BYTES
from .project_store import read_limited,write_new


def register(parser):
    parser.add_argument("brief",type=Path)
    parser.add_argument("context",type=Path)
    parser.add_argument("source",type=Path,help="authored template JSON or recorded replay JSON")
    parser.add_argument("destination",type=Path)
    parser.add_argument("--run-id",required=True)
    parser.add_argument("--provider",choices=("template","replay","configured"),default="template")
    parser.add_argument("--model",default="manual")
    network=parser.add_mutually_exclusive_group()
    network.add_argument("--offline",action="store_true",default=True)
    network.add_argument("--allow-network",action="store_false",dest="offline",
                         help="explicitly permit configured provider; selected story/context leaves this machine for cloud profiles")
    parser.add_argument("--allow-billable",action="store_true",help="explicit cloud billing opt-in")
    parser.add_argument("--budget-profile",type=Path)
    parser.add_argument("--ledger",type=Path)
    parser.add_argument("--checkpoint",type=Path)
    parser.add_argument("--repair-attempts",type=int,choices=(0,1,2),default=0)
    parser.add_argument("--review-mode",choices=("manual",),default="manual")
    parser.set_defaults(fn=execute)


def execute(a):
    from .narrative_planner import make_plan,template_draft
    from .creative_provider import Replay
    try:
        if a.destination.exists() or a.destination.is_symlink():
            raise AetherError("plan destination exists")
        brief=decode(read_limited(a.brief,MAX_BYTES))
        context=decode(read_limited(a.context,MAX_BYTES))
        if a.provider=="configured":
            from .provider_config import load
            from .creative_provider import Creative,Ledger
            from .narrative_planner import validate_brief
            if a.offline or not a.budget_profile or not a.ledger or str(a.source)!="-":
                raise AetherError("configured planning requires source '-', --allow-network, --budget-profile and --ledger")
            profile,r,d=load(a.budget_profile)
            if profile.provider!="local" and not a.allow_billable:
                raise AetherError("cloud planning requires --allow-billable; story material is sent to provider")
            _,b,_=validate_brief(brief)
            if b["provider_policy"]["mode"]!="configured" or (profile.provider!="local" and not (b["provider_policy"]["allow_external"] and b["provider_policy"]["allow_billable"])):
                raise AetherError("brief provider policy denies configured planning")
            profile.check(a.model,False)
            source_hash=sha(read_limited(a.budget_profile,65536))
            provider=Creative(profile,Ledger(a.ledger),r,d)
        else:
            if not a.offline or a.allow_billable or a.budget_profile or a.ledger or a.repair_attempts:
                raise AetherError("offline planning does not accept live-provider options")
            source_raw=read_limited(a.source,MAX_BYTES)
            source=decode(source_raw)
            source_hash=sha(source_raw)
            if a.provider=="template":
                provider=template_draft(brief,context,source)
            else:
                from .project_schema import digest
                from . import schema as S
                provider=Replay({digest(k,"replay key"):canonical(v) for k,v in S.obj(source,"replay").items()})
        checkpoint=None
        if a.checkpoint:
            from .narrative_review import StageCache
            checkpoint=StageCache(a.checkpoint,source_hash)
        result=make_plan(brief,context,provider,run_id=a.run_id,model=a.model,offline=a.offline,review_mode=a.review_mode,
                         checkpoint=checkpoint,repair_attempts=a.repair_attempts)
        write_new(a.destination,result.raw)
        print(json.dumps({"status":result.status,"sha256":result.sha256,"quality":"UNREVIEWED"}))
        return 0
    except OSError as e:
        raise AetherError("local plan operation failed: "+type(e).__name__) from e


def register_review(parser):
    parser.add_argument("brief",type=Path)
    parser.add_argument("context",type=Path)
    parser.add_argument("prior",type=Path)
    parser.add_argument("authored",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--expected-sha256",required=True)
    parser.add_argument("--run-id",required=True)
    parser.set_defaults(fn=review)


def review(a):
    from .narrative_review import revise
    try:
        if a.destination.exists() or a.destination.is_symlink():
            raise AetherError("proposal destination exists")
        result=revise(read_limited(a.prior,MAX_BYTES),a.expected_sha256,decode(read_limited(a.brief,MAX_BYTES)),
                      decode(read_limited(a.context,MAX_BYTES)),decode(read_limited(a.authored,MAX_BYTES)),run_id=a.run_id)
        write_new(a.destination,result.raw)
        print(json.dumps({"status":result.status,"sha256":result.sha256}))
        return 0
    except OSError as e:
        raise AetherError("review operation failed: "+type(e).__name__) from e


def register_commit(parser):
    for k in ("root","brief","context","proposal","authored"):
        parser.add_argument(k,type=Path)
    parser.add_argument("--expected-sha256",required=True)
    parser.add_argument("--expected-head",required=True)
    parser.add_argument("--run-id",required=True)
    parser.set_defaults(fn=commit)


def commit(a):
    from .narrative_review import prepare_commit
    from .project_store import ProjectStore
    try:
        head=prepare_commit(read_limited(a.proposal,MAX_BYTES),a.expected_sha256,decode(read_limited(a.brief,MAX_BYTES)),
                            decode(read_limited(a.context,MAX_BYTES)),decode(read_limited(a.authored,MAX_BYTES)),
                            run_id=a.run_id,store=ProjectStore(a.root),expected_head=a.expected_head)
        print(json.dumps({"head":head,"approval":"REQUIRED"}))
        return 0
    except OSError as e:
        raise AetherError("commit operation failed: "+type(e).__name__) from e


def register_measure(parser):
    parser.add_argument("wav",type=Path)
    parser.add_argument("transcript",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--voice",required=True)
    parser.add_argument("--language",required=True)
    parser.set_defaults(fn=measure)


def measure(a):
    from .narrative_review import wav_measurement
    try:
        if a.destination.exists() or a.destination.is_symlink():
            raise AetherError("measurement destination exists")
        value=wav_measurement(a.voice,a.language,read_limited(a.transcript,65536).decode("utf-8"),
                              read_limited(a.wav,64*1024*1024))
        write_new(a.destination,canonical(value))
        print(json.dumps(value["profile"]))
        return 0
    except (OSError,UnicodeError) as e:
        raise AetherError("measurement operation failed: "+type(e).__name__) from e
