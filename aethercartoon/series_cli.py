"""C4 series CLI. No media or external-provider operations."""
from pathlib import Path
import json
import sqlite3
from .config import AetherError
from .project_schema import decode,MAX_BYTES,canonical,sha
from .project_store import read_limited
from .series_store import Series
from .canon import project


def register(parser):
    sub=parser.add_subparsers(dest="series_command",required=True)
    for name in ("init","inspect","preview","append","fork","export"):
        p=sub.add_parser(name)
        p.add_argument("root",type=Path)
        if name=="init":
            p.add_argument("genesis",type=Path)
        else:
            p.add_argument("--branch",default="main")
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
        else:
            s=Series(a.root)
            if a.series_command=="inspect":
                result=s.inspect(a.branch)
            elif a.series_command=="preview":
                ep=decode(read_limited(a.episode,MAX_BYTES))
                base=s.inspect(a.branch)
                result={"head":base["head"],"proposal_sha256":sha(canonical(ep)),
                        "result":project(s.genesis,base["snapshot"],ep)}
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
