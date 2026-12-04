"""C1 durable run state and idempotent transition ledger.

Only local trusted orchestration may submit stage evidence. A ledger entry is not
an independent media-verification claim. No network or render is performed here.
"""
from __future__ import annotations

from .config import AetherError
from .project_schema import canonical, decode, digest, ident, sha, transition, STATES
from . import schema as S

MAX_RUNS = 4096
MAX_STEPS = 32768
RUN_KEYS = {"id", "episode_id", "revision", "artifact", "policy", "state", "seq"}
STEP_KEYS = {"run_id", "seq", "operation", "from", "to", "evidence"}


def tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _receipt(row):
    S.obj(row, "run", allowed=RUN_KEYS, required=RUN_KEYS)
    for k in ("id", "episode_id"):
        ident(row[k], k)
    for k in ("revision", "artifact"):
        digest(row[k], k)
    S.string(row["policy"], "policy", min_len=1, max_len=128)
    S.integer(row["seq"], "seq", lo=0, hi=MAX_STEPS)
    S.string(row["state"], "state", min_len=1, max_len=32)


def validate_portable(runs, steps, chain, approvals):
    S.arr(runs, "runs", max_len=MAX_RUNS)
    S.arr(steps, "run_steps", max_len=MAX_STEPS)
    revisions = {x["digest"]: x["body"] for x in chain}
    decisions = {(a["revision"],a["artifact_sha256"],a["policy_version"]):a["status"] for a in approvals}
    records = {}
    progress = {}
    operations = set()
    for r in runs:
        _receipt(r)
        if r["id"] in records or r["revision"] not in revisions or r["artifact"] not in revisions[r["revision"]]["artifacts"].values():
            raise AetherError("duplicate or dangling run")
        records[r["id"]] = r
        progress[r["id"]] = ("DRAFT", 0)
    for s in steps:
        S.obj(s, "step", allowed=STEP_KEYS, required=STEP_KEYS)
        rid = ident(s["run_id"], "run_id")
        op = ident(s["operation"], "operation")
        seq = S.integer(s["seq"], "seq", lo=1, hi=MAX_STEPS)
        digest(s["evidence"], "evidence")
        if rid not in records or op in operations:
            raise AetherError("duplicate operation or unknown run")
        old, n = progress[rid]
        if seq != n + 1 or s["from"] != old or transition(old, s["to"]) != s["to"]:
            raise AetherError("broken run history")
        if s["to"] in ("APPROVED","QUEUED","RENDERING","MEDIA_VERIFIED","COMPLETE"):
            r = records[rid]
            if decisions.get((r["revision"],r["artifact"],r["policy"])) != "accepted":
                raise AetherError("run has no exact approval")
        operations.add(op)
        progress[rid] = (s["to"], seq)
    for rid, r in records.items():
        if progress[rid] != (r["state"],r["seq"]):
            raise AetherError("run pointer disagrees with ledger")


def snapshot(store, db):
    existing = tables(db)
    if not {"runs","run_steps"} & existing:
        return [], []  # legacy pre-release store; export/import into a separate new root
    if not {"runs","run_steps"} <= existing:
        raise AetherError("partial run schema")
    runs = []
    steps = []
    for rid, rev, raw in db.execute("SELECT id,revision,body FROM runs ORDER BY id"):
        r = decode(bytes(raw))
        if (r.get("id"),r.get("revision")) != (rid,rev) or canonical(r) != bytes(raw):
            raise AetherError("run index mismatch")
        runs.append(r)
    for rid, seq, op, raw in db.execute("SELECT run_id,seq,operation,body FROM run_steps ORDER BY run_id,seq"):
        s = decode(bytes(raw))
        if (s.get("run_id"),s.get("seq"),s.get("operation")) != (rid,seq,op) or canonical(s) != bytes(raw):
            raise AetherError("step index mismatch")
        steps.append(s)
    chain = [{"digest": h, "body": store._revision(db,h)} for (h,) in db.execute("SELECT digest FROM revisions ORDER BY number")]
    approvals = [decode(bytes(r[0])) for r in db.execute("SELECT body FROM approvals")]
    validate_portable(runs, steps, chain, approvals)
    return runs, steps


def create(store, run_id, episode_id, revision, artifact, policy):
    r = {"id":run_id,"episode_id":episode_id,"revision":revision,"artifact":artifact,"policy":policy,"state":"DRAFT","seq":0}
    _receipt(r)
    with store.transaction() as db:
        if not {"runs","run_steps"} <= tables(db):
            raise AetherError("legacy store: export and import into a new root")
        old = db.execute("SELECT body FROM runs WHERE id=?", (run_id,)).fetchone()
        if old:
            prior = decode(bytes(old[0]))
            if any(prior[k] != r[k] for k in RUN_KEYS - {"state","seq"}):
                raise AetherError("run ID already used for different input")
            return prior
        if store.meta(db,"head") != revision:
            raise AetherError("stale run revision")
        imported = db.execute("SELECT value FROM meta WHERE key='import_head'").fetchone()
        if imported is not None and imported[0] == revision:
            raise AetherError("imported revision is historical; commit and approve a local superseding revision")
        rec = store._revision(db,revision)
        if artifact not in rec["artifacts"].values():
            raise AetherError("run artifact not in revision")
        if db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] >= MAX_RUNS:
            raise AetherError("run limit")
        db.execute("INSERT INTO runs VALUES (?,?,?)",(run_id,revision,canonical(r)))
        store._event(db,"RUN_CREATED",r)
        return r


def advance(store, run_id, expected_seq, target, operation, evidence, *, media_verifier=None):
    """CAS transition. Media acceptance requires a trusted in-process verifier.

    The verifier must independently inspect actual media and return its evidence
    digest. No user-supplied digest alone can cross MEDIA_VERIFIED. C8/C10 will
    supply the actual production integration; this API does not render.
    """
    ident(run_id,"run_id")
    ident(operation,"operation")
    S.integer(expected_seq,"expected_seq",lo=0,hi=MAX_STEPS)
    digest(evidence,"evidence")
    S.string(target,"target",min_len=1,max_len=32)
    # Check idempotency before invoking any callback; callbacks are local, bounded
    # and must be pure verification. Run lock is held for the authoritative check.
    with store.transaction() as db:
        row=db.execute("SELECT body FROM runs WHERE id=?",(run_id,)).fetchone()
        if row is None:
            raise AetherError("unknown run")
        r=decode(bytes(row[0]))
        old=db.execute("SELECT body FROM run_steps WHERE operation=?",(operation,)).fetchone()
        if old:
            s=decode(bytes(old[0]))
            if (s["run_id"],s["seq"],s["to"],s["evidence"]) != (run_id,expected_seq+1,target,evidence):
                raise AetherError("idempotency key conflict")
            return s
        imported = db.execute("SELECT value FROM meta WHERE key='imported_runs'").fetchone()
        if imported and run_id in decode(imported[0].encode("utf-8")):
            raise AetherError("imported run is historical; create a local superseding run")
        if r["seq"] != expected_seq:
            raise AetherError("stale run sequence")
        transition(r["state"],target)
        if target not in ("FAILED","BLOCKED","CANCELLED") and store.meta(db,"head") != r["revision"]:
            raise AetherError("stale run revision; supersede or cancel")
        if target in ("APPROVED","QUEUED","RENDERING","MEDIA_VERIFIED","COMPLETE"):
            row=db.execute("SELECT body FROM approvals WHERE revision=? AND artifact=? AND policy=?",
                           (r["revision"],r["artifact"],r["policy"])).fetchone()
            if row is None or decode(bytes(row[0]))["status"] != "accepted":
                raise AetherError("missing exact approval")
        if target == "MEDIA_VERIFIED":
            if media_verifier is None or media_verifier(r) != evidence:
                raise AetherError("independent media verification required")
        if db.execute("SELECT COUNT(*) FROM run_steps").fetchone()[0] >= MAX_STEPS:
            raise AetherError("run ledger limit")
        s={"run_id":run_id,"seq":expected_seq+1,"operation":operation,"from":r["state"],"to":target,"evidence":evidence}
        r.update(state=target,seq=s["seq"])
        db.execute("INSERT INTO run_steps VALUES (?,?,?,?)",(run_id,s["seq"],operation,canonical(s)))
        db.execute("UPDATE runs SET body=? WHERE id=?",(canonical(r),run_id))
        store._event(db,"RUN_STEP",s)
        return s


def inspect(store):
    with store.transaction(False) as db:
        runs, steps=snapshot(store,db)
        return {"runs":runs,"steps":steps}
