"""Local C3 CLI. Explicit owner-authored input; never renders or commits."""
from __future__ import annotations
import json
from pathlib import Path
from .config import AetherError
from .project_schema import decode,MAX_BYTES
from .project_store import read_limited,write_new


def register(parser):
    parser.add_argument("brief",type=Path)
    parser.add_argument("context",type=Path)
    parser.add_argument("source",type=Path,help="authored template JSON or recorded replay JSON")
    parser.add_argument("destination",type=Path)
    parser.add_argument("--run-id",required=True)
    parser.add_argument("--provider",choices=("template","replay"),default="template")
    parser.add_argument("--model",default="manual")
    parser.add_argument("--offline",action="store_true",default=True,help="planning CLI is offline only in C3")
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
        source=decode(read_limited(a.source,MAX_BYTES))
        if a.provider=="template":
            provider=template_draft(brief,context,source)
        else:
            from .project_schema import canonical,digest
            from . import schema as S
            provider=Replay({digest(k,"replay key"):canonical(v) for k,v in S.obj(source,"replay").items()})
        result=make_plan(brief,context,provider,run_id=a.run_id,model=a.model,offline=True,review_mode=a.review_mode)
        write_new(a.destination,result.raw)
        print(json.dumps({"status":result.status,"sha256":result.sha256,"quality":"UNREVIEWED"}))
        return 0
    except OSError as e:
        raise AetherError("local plan operation failed: "+type(e).__name__) from e
