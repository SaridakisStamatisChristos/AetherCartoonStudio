"""C3 narrative proposals: deterministic planning, not rendering or editorial approval."""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass

from . import schema as S
from .config import AetherError
from .project_schema import Artifact, canonical, sha, ident, ids, seconds, fields, records, text, span
from .creative_provider import Request, Replay, Manual, Creative, ProviderError, MAX_CONTEXT
from dataclasses import replace, asdict

PROMPT_VERSION = "narrative-v2"
MODES = {"clip","dialogue","lesson","short","episode"}
MAX_SCENES = 200
MAX_TURNS = 500
MAX_CAST = 24


def schema_string():
    return {"type":"string"}


def schema_list(item):
    return {"type":"array","items":item}


def schema_object(**kwargs):
    return {"type":"object","properties":kwargs,"required":list(kwargs),"additionalProperties":False}


T = schema_string()
N = {"type":"number"}
ID_LIST = schema_list(T)
THEME_SCHEMA = schema_object(theme=T,logline=T)
BEAT_SCHEMA = schema_object(id=T,goal=T,conflict=T,change=T,entry=T,exit=T,
                           location_id=T,cast=ID_LIST,beats=ID_LIST,assets=ID_LIST,
                           depends_on=ID_LIST,estimated_seconds=N,shot_intent=T)
OUTLINE_SCHEMA = schema_object(scenes=schema_list(BEAT_SCHEMA))
TURN_SCHEMA = schema_object(id=T,speaker=T,text=T,claim_sources=ID_LIST)
ACTION_SCHEMA = schema_object(id=T,subject=T,action=T,start_seconds=N,end_seconds=N)
SCENE_SCHEMA = schema_object(id=T,dialogue=schema_list(TURN_SCHEMA),actions=schema_list(ACTION_SCHEMA),
                             silence_seconds=N)


@dataclass(frozen=True)
class Plan:
    status: str
    raw: bytes
    sha256: str


def _error(code, detail):
    raise AetherError(code+": "+detail)


def _bounded_text(v,path,limit=2000):
    return text(v,path,limit)


def _identity_set(values,path):
    return set(ids(values,path))


def validate_context(value):
    """Owner-authored, bounded capability slice, not a discovery mechanism.

    Voice measurement receipts are explicit observations supplied by the caller.
    They are not verified synthesis results; C7/C8 must reconcile actual audio.
    """
    fields(value,"characters locations assets constraints voice_profiles","planning context")
    characters=records(value["characters"],"characters","actions voice narrator")
    if not 1<=len(characters)<=MAX_CAST:
        _error("CAST_LIMIT","choose 1..24 approved characters")
    cast={}
    for c in characters:
        actions=_identity_set(c["actions"],"character.actions")
        if not actions:
            _error("ACTION_REGISTRY","character requires at least one approved action")
        if c["voice"] is not None:
            ident(c["voice"],"voice")
        S.boolean(c["narrator"],"narrator")
        if c["narrator"] and c["voice"] is None:
            _error("NARRATOR_VOICE","narrator requires an approved voice")
        cast[c["id"]]=c
    loc=_identity_set(value["locations"],"locations")
    if not loc:
        _error("LOCATION_REQUIRED","supply at least one location")
    assets=_identity_set(value["assets"],"assets")
    constraints=fields(value["constraints"],"max_scenes max_cast dialogue_mode age_suitability required_beats forbidden_actions","constraints")
    S.integer(constraints["max_scenes"],"max_scenes",lo=1,hi=MAX_SCENES)
    S.integer(constraints["max_cast"],"max_cast",lo=1,hi=MAX_CAST)
    if constraints["dialogue_mode"] not in ("dialogue","silent","narrator"):
        _error("DIALOGUE_MODE","select dialogue, silent or narrator")
    _bounded_text(constraints["age_suitability"],"age_suitability",128)
    required=_identity_set(constraints["required_beats"],"required_beats")
    forbidden=_identity_set(constraints["forbidden_actions"],"forbidden_actions")
    profiles={}
    for p in records(value["voice_profiles"],"voice_profiles","language words seconds evidence_sha256"):
        _bounded_text(p["language"],"profile.language",32)
        S.integer(p["words"],"profile.words",lo=1,hi=100000)
        S.number(p["seconds"],"profile.seconds",lo=0,hi=86400,lo_open=True)
        from .project_schema import digest
        digest(p["evidence_sha256"],"voice measurement evidence")
        wps=p["words"]/p["seconds"]
        if not 0.1<=wps<=20:
            _error("VOICE_MEASUREMENT","implausible measured word rate")
        profiles[p["id"]]=p
    if len(cast)>constraints["max_cast"]:
        _error("CAST_LIMIT","selected cast exceeds owner limit")
    if constraints["dialogue_mode"]=="narrator" and not any(c["narrator"] for c in cast.values()):
        _error("NARRATOR_REQUIRED","select an approved narrator")
    if constraints["dialogue_mode"]=="dialogue" and not any(c["voice"] and not c["narrator"] for c in cast.values()):
        _error("SPEAKER_REQUIRED","select a speaking character")
    canonical(value,MAX_CONTEXT)
    return cast,loc,assets,constraints,profiles


def validate_brief(brief):
    a=Artifact.parse(brief)
    if a.kind!="brief":
        _error("BRIEF_REQUIRED","expected a C1 brief artifact")
    d=brief["data"]
    if d["mode"] not in MODES:
        _error("MODE_UNSUPPORTED","manual existing screenplays use project migration")
    source_ids=set()
    for source in records(d["sources"],"sources","note"):
        _bounded_text(source["note"],"source.note",8000)
        source_ids.add(source["id"])
    return a,d,source_ids


def validate_theme(value):
    fields(value,"theme logline","theme")
    _bounded_text(value["theme"],"theme")
    _bounded_text(value["logline"],"logline")


def validate_outline(value, context):
    cast,loc,assets,c,profiles=validate_context(context)
    fields(value,"scenes","outline")
    rows=records(value["scenes"],"outline.scenes","goal conflict change entry exit location_id cast beats assets depends_on estimated_seconds shot_intent")
    if not 1<=len(rows)<=c["max_scenes"]:
        _error("SCENE_LIMIT","scene count exceeds owner limit or is empty")
    prior=set()
    required=set()
    for i,r in enumerate(rows):
        for k in ("goal","conflict","change","entry","exit","shot_intent"):
            _bounded_text(r[k],k)
        if ident(r["location_id"],"location_id") not in loc:
            _error("LOCATION_UNRESOLVED",str(r["location_id"]))
        speakers=_identity_set(r["cast"],"scene.cast")
        if not speakers or not speakers<=set(cast) or len(speakers)>c["max_cast"]:
            _error("CAST_UNRESOLVED","scene cast is missing or not approved")
        if not _identity_set(r["assets"],"scene.assets")<=assets:
            _error("ASSET_UNRESOLVED","scene uses an unapproved asset")
        deps=_identity_set(r["depends_on"],"scene.depends_on")
        if not deps<=prior or (i>0 and not deps):
            _error("SCENE_DEPENDENCY","dependency must refer to an earlier scene")
        # C3 supports linear narrative dependencies; C4 will support explicit
        # non-linear and simultaneous timelines. Reject bypassed adjacent state.
        if i and (rows[i-1]["id"] not in deps or r["entry"]!=rows[i-1]["exit"]):
            _error("STATE_CONTRADICTION","adjacent scene entry or dependency differs from prior exit")
        prior.add(r["id"])
        required.update(ids(r["beats"],"scene.beats"))
        S.number(r["estimated_seconds"],"estimated_seconds",lo=0,hi=86400,lo_open=True)
    if not set(c["required_beats"])<=required:
        _error("REQUIRED_BEAT_MISSING","owner-required beat omitted")
    return rows


def validate_scene(value, outline, context, language, source_ids, mode):
    cast,loc,assets,c,profiles=validate_context(context)
    fields(value,"id dialogue actions silence_seconds","scene proposal")
    if value["id"]!=outline["id"]:
        _error("SCENE_IDENTITY","scene result does not match requested ID")
    speakers=set(outline["cast"])
    dialogue=records(value["dialogue"],"dialogue","speaker text claim_sources")
    actions=records(value["actions"],"actions","subject action start_seconds end_seconds")
    if len(dialogue)+len(actions)>MAX_TURNS:
        _error("TURN_LIMIT","too many turns")
    if c["dialogue_mode"]=="silent" and dialogue:
        _error("SILENT_CONSTRAINT","dialogue forbidden")
    if c["dialogue_mode"]!="silent" and not dialogue:
        _error("DIALOGUE_REQUIRED","supply dialogue or choose silent mode")
    spoken=0.0
    flags=[]
    for turn in dialogue:
        who=ident(turn["speaker"],"speaker")
        if who not in speakers or not cast[who]["voice"]:
            _error("SPEAKER_UNRESOLVED",who)
        if (c["dialogue_mode"]=="narrator") != cast[who]["narrator"]:
            _error("NARRATOR_CONSTRAINT","speaker type differs from selected mode")
        line=_bounded_text(turn["text"],"dialogue.text")
        if not line.strip():
            _error("EMPTY_DIALOGUE","blank line")
        refs=_identity_set(turn["claim_sources"],"claim_sources")
        if not refs<=source_ids:
            _error("SOURCE_UNRESOLVED","unknown lesson claim source")
        if mode=="lesson" and not refs:
            flags.append("UNSOURCED_LESSON_LINE:"+turn["id"])
        voice=profiles.get(cast[who]["voice"])
        if voice is None or voice["language"]!=language:
            _error("VOICE_PACING_MISSING","supply matching measured voice profile for "+who)
        spoken+=len(line.split())*voice["seconds"]/voice["words"]
    intervals={}
    end=0.0
    for a in actions:
        who=ident(a["subject"],"subject")
        act=ident(a["action"],"action")
        if who not in speakers or act not in cast[who]["actions"] or act in c["forbidden_actions"]:
            _error("ACTION_UNSUPPORTED",who+":"+act)
        start,stop=span([a["start_seconds"],a["end_seconds"]],"action time")
        if stop>outline["estimated_seconds"]:
            _error("ACTION_TIME","action exceeds requested scene length")
        intervals.setdefault(who,[]).append((start,stop))
        end=max(end,stop)
    for seq in intervals.values():
        seq.sort()
        if any(a[1]>b[0] for a,b in zip(seq,seq[1:])):
            _error("ACTION_CONFLICT","overlapping actions for same actor")
    silence=seconds(value["silence_seconds"],"silence_seconds")
    estimated=max(spoken+silence,end)
    if estimated<=0:
        _error("EMPTY_SCENE","no dialogue, silence or action")
    if estimated>outline["estimated_seconds"]+1e-6:
        _error("SCENE_DURATION","dialogue/action estimate exceeds scene allocation")
    return {"estimated_seconds":estimated,"dialogue_seconds":spoken,"review_flags":flags}


def _request(run,task,operation,model,context,capabilities,output_tokens):
    return Request(run,operation,task,model,PROMPT_VERSION,context,capabilities,output_tokens)


def _select_scene_context(context,row):
    selected=copy.deepcopy(context)
    selected["characters"]=[x for x in context["characters"] if x["id"] in row["cast"]]
    selected["locations"]=[row["location_id"]]
    selected["assets"]=list(row["assets"])
    voices={x["voice"] for x in selected["characters"]}
    selected["voice_profiles"]=[x for x in context["voice_profiles"] if x["id"] in voices]
    return selected


def make_plan(brief,context,provider,*,run_id,model="manual",offline=True,output_tokens=2048,
              cancellation=lambda:False,review_mode="manual",checkpoint=None,repair_attempts=0,authored_review=False):
    """Provider stages share schemas; provider never accepts/commits a plan.

    Every result is revalidated by this independent local contract before use.
    Only trusted Python caller can supply a provider. No renderer imports.
    """
    a,d,sources=validate_brief(brief)
    cast,loc,assets,c,profiles=validate_context(context)
    ident(run_id,"run_id")
    S.integer(repair_attempts,"repair_attempts",lo=0,hi=2)
    if review_mode!="manual":
        _error("REVIEW_MODE","C3 only permits manual review")
    policy=d["provider_policy"]
    if type(authored_review) is not bool or (authored_review and (not isinstance(provider,DraftProvider) or not offline or repair_attempts)):
        _error("REVIEW_POLICY","authored review is a strictly offline template path")
    if isinstance(provider,Creative):
        if policy["mode"]!="configured":
            _error("PROVIDER_POLICY","brief does not authorize configured planning")
        if provider.profile.provider!="local" and (offline or not policy["allow_external"] or not policy["allow_billable"]):
            _error("PROVIDER_POLICY","external planning/billing not authorized by brief")
        provider.profile.check(model,offline)
    elif policy["mode"]=="configured" and not authored_review:
        _error("PROVIDER_POLICY","configured brief requires explicit configured adapter or offline authored review")
    if repair_attempts and not isinstance(provider,Creative):
        _error("REPAIR_POLICY","automatic bounded correction is configured-provider only")
    if checkpoint is not None:
        binding={"brief":a.sha256,"context":sha(canonical(context)),"run":run_id,"model":model,
                 "prompt_version":PROMPT_VERSION,"provider":provider.capabilities(),"repair_attempts":repair_attempts,
                 "offline":offline,"authored_review":authored_review,"output_tokens":output_tokens}
        if isinstance(provider,Creative):
            p=asdict(provider.profile)
            p["models"]=list(p["models"])
            binding["policy"]={"profile":p,"run_limits":asdict(provider.run_limits),"day_limits":asdict(provider.day_limits)}
        checkpoint.bind(binding)
    def invoke(task,operation,pack,caps,schema,validator):
        if cancellation():
            _error("CANCELLED","planning cancelled")
        # C2 operation IDs are unique across all runs in a shared provider ledger.
        # Keep stage identity stable across interruption and different project runs.
        op="stage-"+sha(canonical({"run":run_id,"brief":a.sha256,"stage":operation}))[:48]
        req=_request(run_id,task,op,model,pack,caps,output_tokens)
        identity=req.identity(schema)
        kw={"semantic":validator,"cancellation":cancellation}
        if checkpoint is not None:
            value=checkpoint.get(identity,schema,validator)
            if value is not None:
                return value,identity
        if isinstance(provider,Creative):
            kw["offline"]=offline
        previous=None
        for attempt in range(repair_attempts+1):
            current=req if attempt==0 else replace(req,operation="repair-"+sha(canonical({"operation":op,"attempt":attempt}))[:48])
            try:
                if attempt:
                    value=provider.generate_structured(current,schema,**kw,retry_of=previous,correction=True)
                else:
                    value=provider.generate_structured(current,schema,**kw)
                validator(value)
                if checkpoint is not None:
                    checkpoint.put(identity,value,schema,validator)
                return value,identity
            except ProviderError as e:
                if e.code not in ("INVALID_RESPONSE","EXISTING_INVALID_RESPONSE") or attempt>=repair_attempts:
                    raise
                previous=current.operation
        raise AssertionError("bounded repair loop")
    # Scope the provider context explicitly; no database, files or prior prompts.
    base={k:d[k] for k in ("concept","genre","audience","language","duration_seconds","aspect","fps","style","mode","constraints","sources")}
    caps={"characters":context["characters"],"locations":context["locations"],"assets":context["assets"],
          "constraints":c,"voice_profiles":context["voice_profiles"]}
    theme,theme_hash=invoke("theme","theme",base,caps,THEME_SCHEMA,validate_theme)
    outline,outline_hash=invoke("outline","outline",{"brief":base,"theme":theme},caps,OUTLINE_SCHEMA,lambda v:validate_outline(v,context))
    rows=validate_outline(outline,context)
    artifacts=[]
    outline_art={"schema_version":1,"project_id":a.project_id,"revision":a.revision,"kind":"outline","id":"outline",
                 "data":{"acts":[{"id":"act-one"}],"beats":[{"id":b} for b in sorted({b for r in rows for b in r["beats"]})],
                         "scenes":[{k:r[k] for k in ("id","goal","depends_on","estimated_seconds")} for r in rows]},
                 "extensions":{"narrative":{"theme":theme,"scene_contracts":rows,"prompt_version":PROMPT_VERSION}}}
    Artifact.parse(outline_art)
    artifacts.append(outline_art)
    hashes={"theme":theme_hash,"outline":outline_hash}
    timings=[]
    flags=[]
    for i,row in enumerate(rows):
        selected=_select_scene_context(context,row)
        def check(v):
            return validate_scene(v,row,context,d["language"],sources,d["mode"])
        value,h=invoke("scene",f"scene-{i+1}",{"brief":{k:base[k] for k in ("language","audience","style","mode","sources","constraints")},
                                              "theme":theme,"scene":row},selected,SCENE_SCHEMA,check)
        report=check(value)
        timings.append(report["estimated_seconds"])
        flags.extend(report["review_flags"])
        hashes["scene:"+row["id"]]=h
        sc={"schema_version":1,"project_id":a.project_id,"revision":a.revision,"kind":"scene-plan","id":row["id"],
            "data":{"location_id":row["location_id"],"story_time":sum(timings[:-1]),"cast":row["cast"],"beats":row["beats"],
                    "dialogue":[{k:t[k] for k in ("id","speaker","text")} for t in value["dialogue"]],
                    "actions":[{"id":x["id"],"subject":x["subject"],"action":x["action"],"time_seconds":[x["start_seconds"],x["end_seconds"]]} for x in value["actions"]],
                    "shots":[],"entering_state":{"narrative":row["entry"]},"exiting_state":{"narrative":row["exit"]},
                    "estimated_seconds":report["estimated_seconds"],"asset_refs":row["assets"]},
            "extensions":{"narrative":{"shot_intent":row["shot_intent"],"claims":value["dialogue"],"silence_seconds":value["silence_seconds"]}}}
        Artifact.parse(sc)
        artifacts.append(sc)
    total=sum(timings)
    lo,hi=d["duration_seconds"]
    if not lo<=total<=hi:
        flags.append("DURATION_MISMATCH")
    if d["mode"]=="lesson":
        flags.append("LESSON_FACT_REVIEW_REQUIRED")
    # Quality is never inferred from schema or fixture tests.
    flags.append("EDITORIAL_REVIEW_REQUIRED")
    if c["dialogue_mode"]!="silent":
        flags.append("VOICE_DURATION_RECONCILIATION_REQUIRED")
    body={"schema_version":1,"brief_sha256":a.sha256,"context_sha256":sha(canonical(context)),
          "prompt_version":PROMPT_VERSION,"stage_request_sha256":hashes,"artifacts":artifacts,
          "timing":{"estimated_seconds":total,"target_seconds":d["duration_seconds"],"basis":"owner voice observations; no synthesized duration"},
          "quality":"UNREVIEWED","status":"REVIEW_REQUIRED" if "DURATION_MISMATCH" not in flags else "DURATION_MISMATCH",
          "review_flags":flags}
    raw=canonical(body)
    return Plan(body["status"],raw,sha(raw))


class DraftProvider:
    """Offline deterministic template draft. Not a creative model.

    Owner supplies the scene outline and authored dialogue/action templates.
    No invented lesson facts, no guessed voices or actions.
    """
    def __init__(self,theme,outline,scenes):
        self.theme=copy.deepcopy(theme)
        self.outline=copy.deepcopy(outline)
        self.scenes=copy.deepcopy(scenes)
    def capabilities(self):
        return {"network":False,"structured":True,"template":True}
    def health(self):
        return "LOCAL_READY"
    def usage(self):
        return {"network_requests":0}
    def generate_structured(self,request,schema,budget=None,cancellation=lambda:False,semantic=None):
        if request.task=="theme":
            v=self.theme
        elif request.task=="outline":
            v=self.outline
        elif request.task=="scene":
            v=self.scenes.get(request.context["scene"]["id"])
            if v is None:
                _error("TEMPLATE_MISSING","owner-authored scene missing")
        else:
            _error("UNKNOWN_TASK",request.task)
        return Manual(canonical(v)).generate_structured(request,schema,budget,cancellation,semantic)


def template_draft(brief,context,authored):
    """Small deterministic template expansion from authored scene goals/lines.

    This is not an autonomous creative or fact-generating engine.
    """
    fields(authored,"theme logline scenes","authored template")
    a,d,sources=validate_brief(brief)
    cast,loc,assets,c,profiles=validate_context(context)
    rows=[]
    scenes={}
    for i,r in enumerate(records(authored["scenes"],"authored.scenes",
             "goal conflict change entry exit location_id cast beats assets estimated_seconds shot_intent dialogue actions silence_seconds")):
        row={k:v for k,v in r.items() if k not in ("dialogue","actions","silence_seconds")}
        row["depends_on"]=[rows[-1]["id"]] if rows else []
        rows.append(row)
        scenes[r["id"]]={k:r[k] for k in ("id","dialogue","actions","silence_seconds")}
    return DraftProvider({"theme":authored["theme"],"logline":authored["logline"]},{"scenes":rows},scenes)
