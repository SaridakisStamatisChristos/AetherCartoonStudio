"""C4 series CLI. No media or external-provider operations."""
from pathlib import Path
import json
import sqlite3
from .config import AetherError
from .project_schema import decode,MAX_BYTES,canonical,sha
from .project_store import read_limited
from .series_store import Series
from .canon_history import verify_bundle


def register(parser):
    sub=parser.add_subparsers(dest="series_command",required=True)
    for name in ("init","inspect","preview","append","fork","export","context","verify-export"):
        p=sub.add_parser(name)
        p.add_argument("root",type=Path)
        if name=="init":
            p.add_argument("genesis",type=Path)
        elif name!="verify-export":
            p.add_argument("--branch",default="main")
        if name=="context":
            for k in ("cast","locations","facts","objects"):
                p.add_argument("--"+k,nargs="*",default=[])
        if name in ("preview","append"):
            p.add_argument("episode",type=Path)
        if name=="append":
            p.add_argument("--expected-head",required=True)
            p.add_argument("--expected-proposal",required=True)
            p.add_argument("--reviewer",required=True)
            p.add_argument("--reason",required=True)
        if name=="fork":
            p.add_argument("new_branch")
            p.add_argument("--expected-head",required=True)
            p.add_argument("--at",required=True)
            p.add_argument("--reason",required=True)
        if name=="export":
            p.add_argument("destination",type=Path)
        p.set_defaults(fn=execute)


def execute(a):
    try:
        if a.series_command=="init":
            result=Series.init(a.root,decode(read_limited(a.genesis,MAX_BYTES))).inspect()
        elif a.series_command=="verify-export":
            result=verify_bundle(decode(read_limited(a.root,32*1024*1024),32*1024*1024))
        else:
            s=Series(a.root)
            if a.series_command=="inspect":
                result=s.inspect(a.branch)
            elif a.series_command=="preview":
                ep=decode(read_limited(a.episode,MAX_BYTES))
                result=s.preview(a.branch,ep)
            elif a.series_command=="context":
                result=s.context(a.branch,cast=a.cast,locations=a.locations,facts=a.facts,objects=a.objects)
            elif a.series_command=="append":
                result={"head":s.append(a.branch,decode(read_limited(a.episode,MAX_BYTES)),
                        None if a.expected_head=="none" else a.expected_head,a.expected_proposal,a.reviewer,a.reason)}
            elif a.series_command=="fork":
                result=s.fork(a.branch,a.new_branch,None if a.expected_head=="none" else a.expected_head,
                              None if a.at=="none" else a.at,a.reason)
            else:
                result={"sha256":s.export(a.branch,a.destination)}
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (OSError,sqlite3.Error) as e:
        raise AetherError("series operation failed: "+type(e).__name__) from e
