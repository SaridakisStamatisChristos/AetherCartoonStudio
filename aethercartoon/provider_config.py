"""Owner-only C2 profile template and validation; no network or key collection."""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
import argparse
import json
import sys

from .config import AetherError
from .creative_provider import Profile, Limits, Ledger, Creative, PROVIDERS, MODEL
from .project_schema import decode, canonical
from .project_store import read_limited, write_new
from . import schema as S


def template(provider):
    if provider not in PROVIDERS:
        raise AetherError("unknown provider")
    return {"schema_version":1,"profile":{"provider":provider,"models":[],"enabled":False,
            "allow_external":False,"allow_billable":False,"allow_local":False,
            "input_ceiling":0,"timeout":30,"local_port":11434},
            "run_limits":{"requests":1,"input_tokens":1,"output_tokens":1,"retries":0,"seconds":30},
            "day_limits":{"requests":1,"input_tokens":1,"output_tokens":1,"retries":0,"seconds":30}}


def load(path):
    v=decode(read_limited(Path(path),65536),65536)
    S.obj(v,"config",allowed={"schema_version","profile","run_limits","day_limits"},required={"schema_version","profile","run_limits","day_limits"})
    if type(v["schema_version"]) is not int or v["schema_version"]!=1:
        raise AetherError("unsupported provider config")
    p=v["profile"]
    keys=set(template("gemini")["profile"])
    S.obj(p,"profile",allowed=keys,required=keys)
    if not isinstance(p["provider"],str) or p["provider"] not in PROVIDERS:
        raise AetherError("unknown provider")
    for k in ("enabled","allow_external","allow_billable","allow_local"):
        S.boolean(p[k],k)
    models=S.arr(p["models"],"models",max_len=128)
    if any(not isinstance(m,str) or not MODEL.fullmatch(m) for m in models) or len(set(models))!=len(models):
        raise AetherError("invalid model allowlist")
    S.integer(p["input_ceiling"],"input_ceiling",lo=0,hi=2_000_000)
    S.integer(p["timeout"],"timeout",lo=1,hi=120)
    S.integer(p["local_port"],"local_port",lo=1,hi=65535)
    profile=Profile(**(p|{"models":tuple(models)}))
    limits=[]
    for k in ("run_limits","day_limits"):
        spec=v[k]
        names={"requests","input_tokens","output_tokens","retries","seconds"}
        S.obj(spec,k,allowed=names,required=names)
        limits.append(Limits(**spec))
    if profile.enabled:
        if not models:
            raise AetherError("enabled profile needs an approved model")
        profile.check(models[0],False)
        if any(l.input_tokens<profile.input_ceiling or l.seconds<profile.timeout for l in limits):
            raise AetherError("profile exceeds configured budget")
    return profile,*limits


def configured(path,ledger_path):
    p,r,d=load(path)
    return Creative(p,Ledger(ledger_path),r,d)


def main(argv=None):
    ap=argparse.ArgumentParser(description="Local owner-controlled provider configuration. No model calls.")
    sub=ap.add_subparsers(dest="cmd",required=True)
    t=sub.add_parser("template")
    t.add_argument("provider",choices=sorted(PROVIDERS))
    t.add_argument("destination",type=Path)
    v=sub.add_parser("validate")
    v.add_argument("config",type=Path)
    u=sub.add_parser("usage")
    u.add_argument("ledger",type=Path)
    r=sub.add_parser("recover")
    r.add_argument("ledger",type=Path)
    r.add_argument("--confirm-no-active-workers",action="store_true",required=True)
    c=sub.add_parser("reconcile")
    c.add_argument("ledger",type=Path)
    c.add_argument("provider",choices=sorted(PROVIDERS))
    c.add_argument("operation")
    c.add_argument("evidence_sha256")
    c.add_argument("--confirm",action="store_true",required=True)
    a=ap.parse_args(argv)
    try:
        if a.cmd=="template":
            if a.destination.exists() or a.destination.is_symlink():
                raise AetherError("destination exists")
            write_new(a.destination,canonical(template(a.provider)))
            result={"created":True,"enabled":False}
        elif a.cmd=="validate":
            profile,*_=load(a.config)
            result={"valid":True,"enabled":profile.enabled,"provider":profile.provider,"health":"UNVERIFIED"}
        elif a.cmd=="usage":
            result=Ledger(a.ledger).usage()
        elif a.cmd=="recover":
            result={"unknown":Ledger(a.ledger).recover()}
        else:
            Ledger(a.ledger).reconcile(a.provider,a.operation,a.evidence_sha256,confirmed=a.confirm)
            result={"reconciled":True,"reservation_released":False}
        print(json.dumps(result,indent=2))
        return 0
    except (AetherError,OSError) as exc:
        print("provider configuration operation failed:",type(exc).__name__,file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
