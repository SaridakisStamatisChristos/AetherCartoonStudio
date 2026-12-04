"""Explicit local asset import/inspection; never called by creative output."""
from pathlib import Path
import json

from .project_assets import AssetStore
from .project_store import ProjectStore, read_limited
from .project_schema import decode


def register(parser):
    sub=parser.add_subparsers(dest="asset_command",required=True)
    p=sub.add_parser("import")
    p.add_argument("root",type=Path)
    p.add_argument("source",type=Path)
    p.add_argument("metadata",type=Path)
    p.add_argument("--asset-root",required=True,type=Path)
    p.set_defaults(fn=execute)
    p=sub.add_parser("inspect")
    p.add_argument("root",type=Path)
    p.add_argument("receipt")
    p.set_defaults(fn=execute)


def execute(args):
    assets=AssetStore(ProjectStore(args.root))
    if args.asset_command=="import":
        result=assets.ingest(args.source,args.asset_root,decode(read_limited(args.metadata,16384)))
    else:
        receipt,_=assets.resolve(args.receipt)
        result={"receipt_sha256":args.receipt,"receipt":receipt}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0
