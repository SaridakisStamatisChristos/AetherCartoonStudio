"""C4 immutable historical scene references and warning receipts.

The projection of an accepted episode is never edited. A historical replay
references exact accepted scene bytes on an ancestor, rather than inventing
events in the past. New historical events require a retcon branch.
"""
from __future__ import annotations
from . import schema as S
from .config import AetherError
from .project_schema import canonical,sha,digest,ident,text,fields,records
from .canon import project,tick,entity_index,MAX_SCENES


def project_episode(genesis,prior,episode,history=()):
    """Extend pure projection without changing old episode receipt format."""
    required={"id","prior_sha256","scenes","summary"}
    S.obj(episode,"episode",allowed=required|{"flashbacks","exceptions","project_link"},required=required)
    if not any(k in episode for k in ("flashbacks","exceptions","project_link")):
        return project(genesis,prior,episode)
    core={k:episode[k] for k in required}
    ident(core["id"],"episode id")
    text(core["summary"],"episode summary",4000)
    if digest(core["prior_sha256"],"prior snapshot")!=sha(canonical(prior)):
        raise AetherError("STALE_EPISODE: base snapshot changed")
    scenes=S.arr(core["scenes"],"scenes",max_len=MAX_SCENES)
    flashbacks=records(episode.get("flashbacks",[]),"flashbacks",
                       "episode_revision scene_id scene_sha256 presentation_start presentation_end")
    if not 1<=len(scenes)+len(flashbacks)<=MAX_SCENES:
        raise AetherError("SCENE_LIMIT: invalid total scene count")
    source={key:v for key,v in history}
    if len(source)!=len(history):
        raise AetherError("invalid historical episode chain")
    intervals=[]
    seen=set()
    for scene in scenes:
        S.obj(scene,"scene",required={"id","presentation_start","presentation_end"})
        key=ident(scene["id"],"scene")
        if key in seen:
            raise AetherError("duplicate scene ID")
        seen.add(key)
        intervals.append((tick(scene["presentation_start"],"presentation_start"),
                          tick(scene["presentation_end"],"presentation_end"),key))
    refs=[]
    for row in flashbacks:
        key=row["id"]
        if key in seen:
            raise AetherError("duplicate presentation scene ID")
        seen.add(key)
        rev=digest(row["episode_revision"],"historical episode")
        sid=ident(row["scene_id"],"historical scene")
        expected=digest(row["scene_sha256"],"historical scene digest")
        if rev not in source:
            raise AetherError("FLASHBACK_ANCESTOR: source is not an accepted ancestor")
        accepted=source[rev]
        original=next((x for x in accepted["episode"]["scenes"] if x["id"]==sid),None)
        if original is None or sha(canonical(original))!=expected:
            raise AetherError("FLASHBACK_SOURCE: scene missing or digest mismatch")
        if original["story_end"]>prior["through_tick"]:
            raise AetherError("FLASHBACK_TIME: source not in accepted past")
        ps=tick(row["presentation_start"],"flashback presentation start")
        pe=tick(row["presentation_end"],"flashback presentation end")
        intervals.append((ps,pe,key))
        refs.append({"id":key,"source_revision":rev,"scene_id":sid,"scene_sha256":expected,
                     "story_start":original["story_start"],"story_end":original["story_end"],
                     "presentation_start":ps,"presentation_end":pe})
    end=0
    for start,stop,key in sorted(intervals):
        if start>=stop or start<end:
            raise AetherError("PRESENTATION_OVERLAP: invalid or overlapping presentation interval")
        end=stop
    if scenes:
        result=project(genesis,prior,core)
    else:
        # A replay-only episode cannot change story time, state or event IDs.
        entities=entity_index(genesis)
        warnings=[{"code":"UNRESOLVED_THREAD","scene":None,"subject":r["subject"]}
                  for r in prior["state"] if r["claim"]=="objective" and r["attribute"]=="status"
                  and entities[r["subject"]]["kind"]=="thread" and r["value"]=="open"]
        result={"snapshot":prior,"snapshot_sha256":sha(canonical(prior)),"warnings":warnings}
    if "flashbacks" in episode:
        result["flashbacks"]=sorted(refs,key=lambda r:(r["presentation_start"],r["id"]))
    if "exceptions" in episode:
        result["exceptions"]=validate_exceptions(episode["exceptions"],result["warnings"])
    if "project_link" in episode:
        from .canon_project import check_link
        result["project_link"]=check_link(episode["project_link"],episode)
    canonical(result)
    return result


def validate_exceptions(rows,warnings):
    """Editorial acknowledgement only. Hard contradictions have no bypass.

    A receipt must bind a specific emitted warning's canonical digest. Evidence
    digest is caller-supplied; this records its identity, not proof of truth.
    """
    allowed={"TRAVEL_RULE_UNKNOWN","UNKNOWN_LOCATION","UNRELIABLE_NARRATOR","FORESHADOWING","UNRESOLVED_THREAD"}
    available={sha(canonical(w)):w for w in warnings if w["code"] in allowed}
    seen=set()
    result=[]
    for r in S.arr(rows,"exceptions",max_len=512):
        fields(r,"warning_sha256 reason evidence_sha256","exception")
        key=digest(r["warning_sha256"],"warning digest")
        digest(r["evidence_sha256"],"exception evidence")
        text(r["reason"],"exception reason",2000)
        if not r["reason"].strip():
            raise AetherError("EXCEPTION_REASON: empty reason")
        if key not in available or key in seen:
            raise AetherError("EXCEPTION_SCOPE: warning absent, stale or already acknowledged")
        seen.add(key)
        result.append(dict(r))
    return sorted(result,key=lambda r:r["warning_sha256"])


def verify_bundle(bundle):
    """Independently rebuild the linear accepted history from portable bytes.

    Original branch provenance remains metadata; not proof of omitted sibling
    branches. Verify every included proposal, receipt, parent and snapshot.
    """
    fields(bundle,"schema_version genesis branch branch_provenance head episodes end_snapshot","series export")
    if type(bundle["schema_version"]) is not int or bundle["schema_version"]!=1:
        raise AetherError("unsupported export version")
    ident(bundle["branch"],"branch")
    S.obj(bundle["branch_provenance"],"branch provenance")
    from .canon import snapshot
    genesis=bundle["genesis"]
    current=snapshot(genesis)
    parent=None
    history=[]
    ids=set()
    for r in S.arr(bundle["episodes"],"episodes",max_len=1024):
        fields(r,"digest body","episode receipt")
        key=digest(r["digest"],"episode receipt digest")
        v=r["body"]
        fields(v,"schema_version genesis_sha256 parent episode result review","episode record")
        if (type(v["schema_version"]) is not int or v["schema_version"]!=1 or
            key!=sha(canonical(v)) or v["parent"]!=parent or
            v["genesis_sha256"]!=current["genesis_sha256"]):
            raise AetherError("corrupt exported episode chain")
        fields(v["review"],"reviewer reason proposal_sha256","review")
        text(v["review"]["reviewer"],"reviewer",256)
        text(v["review"]["reason"],"reason",2000)
        if v["review"]["proposal_sha256"]!=sha(canonical(v["episode"])):
            raise AetherError("exported review digest mismatch")
        eid=ident(v["episode"]["id"],"episode id")
        if eid in ids:
            raise AetherError("duplicate exported episode")
        ids.add(eid)
        result=project_episode(genesis,current,v["episode"],history)
        if result!=v["result"]:
            raise AetherError("exported canon projection mismatch")
        current=result["snapshot"]
        history.append((key,v))
        parent=key
    if parent!=bundle["head"] or current!=bundle["end_snapshot"]:
        raise AetherError("exported head or snapshot mismatch")
    return {"head":parent,"episodes":len(history),"snapshot_sha256":sha(canonical(current)),"verified":True}
