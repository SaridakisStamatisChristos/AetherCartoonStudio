"""C4 immutable project-plan receipts and C1 story bible projection.

No distributed transaction: a series append reads immutable C1 source bytes
and commits only the series database. Later project edits cannot change them.
"""
from __future__ import annotations
from . import schema as S
from .config import AetherError
from .project_schema import Artifact,canonical,decode,sha,ident,digest,fields,records
from .project_store import ProjectStore
from .canon import entity_index


def build_link(store,revision,outline_id,scene_map):
    """Read an exact accepted local revision; no project writes."""
    digest(revision,"project revision")
    ident(outline_id,"outline")
    S.obj(scene_map,"scene map")
    with store.transaction(False) as db:
        r=store._revision(db,revision)
        mapping=r["artifacts"]
        key="outline:"+outline_id
        if key not in mapping:
            raise AetherError("PLAN_OUTLINE_MISSING")
        outline=decode(store._object(mapping[key]).raw)
        plans={}
        for sid,pid in scene_map.items():
            ident(sid,"canon scene")
            ident(pid,"scene plan")
            k="scene-plan:"+pid
            if k not in mapping:
                raise AetherError("PLAN_SCENE_MISSING")
            plans[pid]=decode(store._object(mapping[k]).raw)
        receipt={"revision_sha256":revision,"revision":r,"outline":outline,
                 "scene_map":dict(scene_map),"plans":plans}
        canonical(receipt)
        return receipt


def check_link(receipt,episode):
    fields(receipt,"revision_sha256 revision outline scene_map plans","project link")
    r=receipt["revision"]
    fields(r,"schema_version project_id number parent artifacts","linked revision")
    if type(r["schema_version"]) is not int or r["schema_version"]!=1:
        raise AetherError("PLAN_VERSION")
    if digest(receipt["revision_sha256"],"revision")!=sha(canonical(r)):
        raise AetherError("PLAN_REVISION_DIGEST")
    ident(r["project_id"],"project")
    number=S.integer(r["number"],"revision number",lo=1)
    if r["parent"] is not None:
        digest(r["parent"],"revision parent")
    mapping=S.obj(r["artifacts"],"revision artifacts")
    def check(value,kind):
        a=Artifact.parse(value)
        if a.kind!=kind or a.project_id!=r["project_id"] or a.revision>number:
            raise AetherError("PLAN_ARTIFACT_IDENTITY")
        if mapping.get(kind+":"+a.artifact_id)!=a.sha256:
            raise AetherError("PLAN_ARTIFACT_DIGEST")
        return a
    outline=receipt["outline"]
    check(outline,"outline")
    scene_map=S.obj(receipt["scene_map"],"scene map")
    plans=S.obj(receipt["plans"],"scene plans")
    proposed=records(episode["scenes"],"episode scenes")
    if set(scene_map)!={x["id"] for x in proposed}:
        raise AetherError("PLAN_SCENE_COVERAGE")
    targets=[ident(x,"scene plan ID") for x in scene_map.values()]
    if len(set(targets))!=len(targets) or set(plans)!=set(targets):
        raise AetherError("PLAN_SCENE_COVERAGE")
    if set(targets)!={s["id"] for s in outline["data"]["scenes"]}:
        raise AetherError("PLAN_OUTLINE_COVERAGE")
    for sc in proposed:
        pid=scene_map[sc["id"]]
        p=plans[pid]
        if check(p,"scene-plan").artifact_id!=pid:
            raise AetherError("PLAN_SCENE_IDENTITY")
        data=p["data"]
        if data["location_id"]!=sc["location"] or set(data["cast"])!=set(sc["cast"]):
            raise AetherError("PLAN_SCENE_CONTINUITY")
    canonical(receipt)
    return {"project_id":r["project_id"],"revision_sha256":receipt["revision_sha256"],
            "receipt_sha256":sha(canonical(receipt))}


def verify_local_link(store,episode):
    receipt=episode["project_link"]
    summary=check_link(receipt,episode)
    local=build_link(store,receipt["revision_sha256"],receipt["outline"]["id"],receipt["scene_map"])
    if local!=receipt:
        raise AetherError("PLAN_LOCAL_SOURCE_MISMATCH")
    return summary


def bible_artifact(genesis,current,*,project_id,revision,artifact_id,canon_revision,series_head):
    """An immutable C1 bible envelope derived from an accepted snapshot.

    Preserve all typed state in the extension. The ordinary C1 lists are an
    index, not a second authority. No inference from free prose.
    """
    entities=entity_index(genesis)
    if series_head is not None:
        digest(series_head,"series head")
    categories={"character":"cast","place":"setting","relationship":"relationships","fact":"facts","thread":"unresolved_threads"}
    data={k:[] for k in ("cast","setting","timeline","relationships","facts","world_rules","unresolved_threads")}
    data["canon_revision"]=canon_revision
    for key,e in sorted(entities.items()):
        cat=categories.get(e["kind"])
        if cat is None:
            continue
        rows=[r for r in current["state"] if r["subject"]==key]
        if cat=="unresolved_threads" and any(r["claim"]=="objective" and r["attribute"]=="status" and r["value"]=="closed" for r in rows):
            continue
        data[cat].append({"id":key,"entity":e,"state":rows})
    data["timeline"]=[{"id":"end-state","through_tick":current["through_tick"]}]
    data["world_rules"]=[{"id":f"travel-{i+1}","rule":r} for i,r in enumerate(genesis["travel_rules"])]
    result={"schema_version":1,"project_id":project_id,"kind":"bible","id":artifact_id,"revision":revision,
            "data":data,"extensions":{"canon":{"series_id":genesis["series_id"],"series_head":series_head,
                "snapshot_sha256":sha(canonical(current)),"snapshot":current,"genesis_sha256":current["genesis_sha256"]}}}
    Artifact.parse(result)
    return result
