"""C4 deterministic canon projection. Story chronology is distinct from presentation."""
from __future__ import annotations
import copy
from .config import AetherError
from .project_schema import canonical,sha,ident,digest,fields,records,ids,text
from . import schema as S

MAX_ENTITIES=1024
MAX_EVENTS=4096
MAX_SCENES=512
UNKNOWN={"state":"unknown"}
KINDS={"character","place","object","fact","thread","relationship"}
OBJECTIVE={"location","costume","injury","holder","status","truth","relation"}
CLAIMS={"objective","belief","narrator","planned"}
# All times are integer story/presentation ticks, with explicit scale in genesis.
# Not film frame numbers; no implicit chronology conversion.


def fail(code,detail):
    raise AetherError(code+": "+detail)


def tick(value,path):
    return S.integer(value,path,lo=0,hi=10**12)


def token(value,path):
    return ident(value,path)


def entity_index(genesis):
    fields(genesis,"schema_version series_id ticks_per_second entities initial_state travel_rules","canon genesis")
    if type(genesis["schema_version"]) is not int or genesis["schema_version"]!=1:
        fail("CANON_VERSION","unsupported genesis")
    ident(genesis["series_id"],"series_id")
    S.integer(genesis["ticks_per_second"],"ticks_per_second",lo=1,hi=1000000)
    entities={}
    for e in records(genesis["entities"],"entities","kind name identity_sha256 voice"):
        if e["kind"] not in ("character","place","object","fact","thread","relationship"):
            fail("ENTITY_KIND","unknown entity type")
        text(e["name"],"entity name",256)
        digest(e["identity_sha256"],"identity digest")
        if e["voice"] is not None:
            if e["kind"]!="character":
                fail("ENTITY_VOICE","only characters have a voice")
            ident(e["voice"],"voice")
        entities[e["id"]]=copy.deepcopy(e)
    if not entities or len(entities)>MAX_ENTITIES:
        fail("ENTITY_LIMIT","select 1..1024 stable entities")
    return entities


def ref(entities,key,kind=None):
    ident(key,"entity reference")
    if key not in entities or (kind is not None and entities[key]["kind"]!=kind):
        fail("UNKNOWN_ENTITY","missing or incompatible entity "+key)
    return key


def key_for(entities,subject,attribute,claim,actor):
    ref(entities,subject)
    if claim not in ("objective","belief","narrator","planned"):
        fail("CLAIM_KIND","unsupported claim")
    if claim=="belief":
        ref(entities,actor,"character")
        if attribute!="truth" or entities[subject]["kind"]!="fact":
            fail("BELIEF_KIND","beliefs refer to registered facts")
    elif actor is not None:
        fail("ACTOR_SCOPE","non-belief state has no actor")
    if not isinstance(attribute,str) or attribute not in OBJECTIVE:
        fail("ATTRIBUTE","unrecognized state field")
    kinds={"location":{"character","object"},"costume":{"character"},"injury":{"character"},
           "holder":{"object"},"status":{"thread","character","object"},"truth":{"fact"},"relation":{"relationship"}}
    if entities[subject]["kind"] not in kinds[attribute]:
        fail("ATTRIBUTE_KIND","attribute incompatible with entity")
    return (claim,actor or "-",subject,attribute)


def check_value(entities,attribute,value):
    if value==UNKNOWN:
        return
    if attribute=="location":
        ref(entities,value,"place")
    elif attribute=="holder":
        if value is not None:
            ref(entities,value,"character")
    elif attribute=="truth":
        S.boolean(value,"fact truth")
    else:
        text(value,"state value",512)


def state_row(entities,row):
    fields(row,"subject attribute claim actor value","state row")
    key=key_for(entities,row["subject"],row["attribute"],row["claim"],row["actor"])
    check_value(entities,row["attribute"],row["value"])
    return key,copy.deepcopy(row["value"])


def state_rows(state):
    return [{"claim":claim,"actor":None if actor=="-" else actor,"subject":subject,"attribute":attribute,
             "value":copy.deepcopy(value)} for (claim,actor,subject,attribute),value in sorted(state.items())]


def genesis_state(genesis):
    entities=entity_index(genesis)
    state={}
    for row in S.arr(genesis["initial_state"],"initial_state",max_len=MAX_EVENTS):
        k,v=state_row(entities,row)
        if k in state:
            fail("DUPLICATE_STATE","initial state repeats key")
        state[k]=v
    travel={}
    for row in S.arr(genesis["travel_rules"],"travel rules",max_len=MAX_EVENTS):
        fields(row,"origin destination min_ticks","travel rule")
        a=ref(entities,row["origin"],"place")
        b=ref(entities,row["destination"],"place")
        t=tick(row["min_ticks"],"minimum travel")
        if a==b or (a,b) in travel:
            fail("TRAVEL_RULE","duplicate or self travel rule")
        travel[a,b]=t
    canonical(genesis)
    return entities,state,travel


def snapshot(genesis):
    _,state,_=genesis_state(genesis)
    return {"schema_version":1,"genesis_sha256":sha(canonical(genesis)),"through_tick":0,
            "state":state_rows(state),"introduced":[],"event_ids":[],"last_seen":[]}


def _load_snapshot(genesis,prior):
    entities,initial,travel=genesis_state(genesis)
    fields(prior,"schema_version genesis_sha256 through_tick state introduced event_ids last_seen","snapshot")
    if type(prior["schema_version"]) is not int or prior["schema_version"]!=1 or prior["genesis_sha256"]!=sha(canonical(genesis)):
        fail("SNAPSHOT_IDENTITY","snapshot does not belong to genesis")
    through=tick(prior["through_tick"],"snapshot through")
    state={}
    for row in S.arr(prior["state"],"snapshot state",max_len=MAX_EVENTS*2):
        k,v=state_row(entities,row)
        if k in state:
            fail("DUPLICATE_STATE","snapshot repeats key")
        state[k]=v
    introduced=set(ids(prior["introduced"],"introduced"))
    for who in introduced:
        ref(entities,who,"character")
    event_ids=set(ids(prior["event_ids"],"event ids"))
    seen={}
    for row in records(prior["last_seen"],"last seen","location tick"):
        who=ref(entities,row["id"],"character")
        loc=ref(entities,row["location"],"place")
        when=tick(row["tick"],"last seen tick")
        if when>through or who not in introduced:
            fail("LAST_SEEN","invalid prior observation")
        seen[who]=(loc,when)
    return entities,state,travel,through,introduced,event_ids,seen


def _check_scene(entities,row):
    fields(row,"id story_start story_end presentation_start presentation_end location cast introductions appearances claims events","scene")
    ss,se=tick(row["story_start"],"story_start"),tick(row["story_end"],"story_end")
    ps,pe=tick(row["presentation_start"],"presentation_start"),tick(row["presentation_end"],"presentation_end")
    if ss>=se or ps>=pe:
        fail("SCENE_INTERVAL","nonpositive interval")
    ref(entities,row["location"],"place")
    cast=set(ids(row["cast"],"cast"))
    intro=set(ids(row["introductions"],"introductions"))
    if not intro<=cast:
        fail("INTRODUCTION","introduction outside scene cast")
    for who in cast:
        ref(entities,who,"character")
    appearances=records(row["appearances"],"appearances","identity_sha256 voice")
    if {a["id"] for a in appearances}!=cast:
        fail("APPEARANCE_MISSING","every cast member needs an identity receipt")
    for a in appearances:
        e=entities[a["id"]]
        if a["identity_sha256"]!=e["identity_sha256"] or a["voice"]!=e["voice"]:
            fail("IDENTITY_DRIFT",a["id"])
    claims=S.arr(row["claims"],"claims",max_len=MAX_EVENTS)
    for c in claims:
        fields(c,"speaker fact value kind","claim")
        if c["kind"] not in ("belief","narrator","objective","planned"):
            fail("CLAIM_KIND","unsupported spoken claim")
        ref(entities,c["fact"],"fact")
        S.boolean(c["value"],"claim value")
        if c["kind"]=="belief":
            if ref(entities,c["speaker"],"character") not in cast:
                fail("CLAIM_SPEAKER","speaker absent")
        elif c["speaker"] is not None:
            fail("CLAIM_SPEAKER","non-character claim must have null speaker")
    events=records(row["events"],"events","tick preconditions effects")
    for e in events:
        when=tick(e["tick"],"event tick")
        if not ss<=when<se:
            fail("EVENT_TIME","event outside its scene")
        for group in ("preconditions","effects"):
            entries=S.arr(e[group],group,max_len=128)
            keys=[]
            for x in entries:
                k,_=state_row(entities,x)
                keys.append(k)
                if k[0]=="objective" and entities[k[2]]["kind"]=="character" and k[2] not in cast:
                    fail("ACTION_STATE","objective character effect outside scene cast")
            if len(set(keys))!=len(keys):
                fail("DUPLICATE_EFFECT","event repeats a state key")
        if not e["effects"]:
            fail("EMPTY_EVENT","event has no effect")
        # Possession is a transfer, not an unconstrained overwrite. Require an
        # explicit prior holder (or explicitly unknown) and co-present actors.
        for change in e["effects"]:
            if change["claim"]=="objective" and change["attribute"]=="holder":
                prior=[p for p in e["preconditions"] if p["claim"]=="objective" and p["subject"]==change["subject"] and p["attribute"]=="holder"]
                if len(prior)!=1:
                    fail("POSSESSION_PRECONDITION",change["subject"])
                for holder in (prior[0]["value"],change["value"]):
                    if isinstance(holder,str) and holder not in cast:
                        fail("POSSESSION_ABSENT",holder)
    return ss,se,ps,pe,cast,intro


def project(genesis,prior,episode):
    """Pure event projection; input objects never mutated.

    Presentation permits flashbacks and simultaneous story scenes. Historical
    flashbacks earlier than the accepted snapshot are read-only and currently
    need the series history layer (next slice), never mutate accepted past.
    Events at the same tick read one pre-state, then apply disjoint writes.
    """
    entities,state,travel,through,introduced,event_ids,seen=_load_snapshot(genesis,prior)
    fields(episode,"id prior_sha256 scenes summary","episode")
    ident(episode["id"],"episode id")
    digest(episode["prior_sha256"],"prior snapshot digest")
    if episode["prior_sha256"]!=sha(canonical(prior)):
        fail("STALE_EPISODE","base snapshot changed")
    text(episode["summary"],"episode summary",4000)
    scenes=records(episode["scenes"],"scenes","story_start story_end presentation_start presentation_end location cast introductions appearances claims events")
    if not 1<=len(scenes)<=MAX_SCENES:
        fail("SCENE_LIMIT","episode scene count outside bounds")
    warnings=[]
    timeline={}
    intervals={}
    presentation_end=0
    count=0
    final_tick=through
    def bucket(t):
        return timeline.setdefault(t,{"enter":[],"events":[],"exit":[]})
    checked=[(row,_check_scene(entities,row)) for row in scenes]
    for row,(ss,se,ps,pe,cast,intro) in sorted(checked,key=lambda x:(x[1][2],x[0]["id"])):
        if ps<presentation_end:
            fail("PRESENTATION_OVERLAP","presentation intervals overlap")
        presentation_end=pe
        if ss<through:
            fail("HISTORICAL_FLASHBACK","earlier accepted history requires historical projection")
        final_tick=max(final_tick,se)
        for who in cast:
            intervals.setdefault(who,[]).append((ss,se,row["location"],row["id"]))
        bucket(ss)["enter"].append(row)
        bucket(se)["exit"].append(row)
        for e in row["events"]:
            if e["id"] in event_ids:
                fail("DUPLICATE_EVENT",e["id"])
            event_ids.add(e["id"])
            bucket(e["tick"])["events"].append(e)
            count+=1
    if count>MAX_EVENTS or len(event_ids)>MAX_EVENTS:
        fail("EVENT_LIMIT","event count exceeds bounded ledger")
    for who,ranges in intervals.items():
        ranges.sort()
        for a,b in zip(ranges,ranges[1:]):
            if a[1]>b[0]:
                fail("SIMULTANEOUS_CAST","character appears in overlapping scenes: "+who)
    for when,b in sorted(timeline.items()):
        # End observations before new scene entry at the same tick.
        for r in sorted(b["exit"],key=lambda x:x["id"]):
            for who in r["cast"]:
                seen[who]=(r["location"],when)
        for r in sorted(b["enter"],key=lambda x:x["id"]):
            for who in r["introductions"]:
                if who in introduced:
                    fail("DUPLICATE_INTRODUCTION",who)
                introduced.add(who)
            for who in r["cast"]:
                if who not in introduced:
                    fail("MISSING_INTRODUCTION",who)
                prev=seen.get(who)
                if prev and prev[0]!=r["location"]:
                    duration=travel.get((prev[0],r["location"]))
                    if duration is None:
                        warnings.append({"code":"TRAVEL_RULE_UNKNOWN","scene":r["id"],"subject":who})
                    elif when-prev[1]<duration:
                        fail("IMPOSSIBLE_TRAVEL",who)
                loc=state.get(("objective","-",who,"location"),UNKNOWN)
                if loc!=UNKNOWN and loc!=r["location"]:
                    fail("LOCATION_CONTRADICTION",who)
                if loc==UNKNOWN:
                    warnings.append({"code":"UNKNOWN_LOCATION","scene":r["id"],"subject":who})
            # Claims at scene entry; prior events at the same tick have not fired.
            for c in r["claims"]:
                truth=state.get(("objective","-",c["fact"],"truth"),UNKNOWN)
                if c["kind"]=="belief":
                    known=state.get(("belief",c["speaker"],c["fact"],"truth"),UNKNOWN)
                    if known==UNKNOWN or known!=c["value"]:
                        fail("UNKNOWN_FACT",c["speaker"]+":"+c["fact"])
                elif c["kind"]=="objective" and truth!=c["value"]:
                    fail("FACT_CONTRADICTION",c["fact"])
                elif c["kind"]=="narrator" and truth!=c["value"]:
                    warnings.append({"code":"UNRELIABLE_NARRATOR","scene":r["id"],"subject":c["fact"]})
                elif c["kind"]=="planned":
                    warnings.append({"code":"FORESHADOWING","scene":r["id"],"subject":c["fact"]})
        writes={}
        for e in sorted(b["events"],key=lambda x:x["id"]):
            for r in e["preconditions"]:
                k,v=state_row(entities,r)
                if state.get(k,UNKNOWN)!=v:
                    fail("PRECONDITION_FAILED",e["id"]+":"+r["subject"]+":"+r["attribute"])
            for r in e["effects"]:
                k,v=state_row(entities,r)
                if k in writes:
                    fail("SIMULTANEOUS_WRITE",e["id"]+":"+r["subject"])
                writes[k]=v
        state.update(writes)
    for k,v in sorted(state.items()):
        if k[0]=="objective" and k[3]=="status" and entities[k[2]]["kind"]=="thread" and v=="open":
            warnings.append({"code":"UNRESOLVED_THREAD","scene":None,"subject":k[2]})
    end={"schema_version":1,"genesis_sha256":prior["genesis_sha256"],"through_tick":final_tick,
         "state":state_rows(state),"introduced":sorted(introduced),"event_ids":sorted(event_ids),
         "last_seen":[{"id":who,"location":loc,"tick":t} for who,(loc,t) in sorted(seen.items())]}
    canonical(end)
    return {"snapshot":end,"snapshot_sha256":sha(canonical(end)),"warnings":warnings}


def diff(before,after):
    def keyed(rows):
        return {(r["claim"],r["actor"] or "-",r["subject"],r["attribute"]):r["value"] for r in rows}
    a,b=keyed(before["state"]),keyed(after["state"])
    return [{"key":list(k),"before":a.get(k,UNKNOWN),"after":b.get(k,UNKNOWN)}
            for k in sorted(set(a)|set(b)) if a.get(k,UNKNOWN)!=b.get(k,UNKNOWN)]


def context_slice(genesis,current,*,cast,locations,facts,objects,summary):
    """Exact ID join, bounded scene-specific state, no full-history repaste."""
    entities,_,_,_,_,_,_=_load_snapshot(genesis,current)
    selected=set()
    for values,kind in ((cast,"character"),(locations,"place"),(facts,"fact"),(objects,"object")):
        for v in ids(values,kind):
            selected.add(ref(entities,v,kind))
    if len(selected)>64:
        fail("CONTEXT_LIMIT","select at most 64 relevant entities")
    text(summary,"episode summary",4000)
    rows=[r for r in current["state"] if r["subject"] in selected and (r["actor"] is None or r["actor"] in selected)]
    result={"snapshot_sha256":sha(canonical(current)),"entities":[entities[k] for k in sorted(selected)],
            "state":rows,"summary":summary,"summary_source_sha256":sha(canonical(current))}
    canonical(result,128*1024)
    return result
