"""C5 pinned ACE catalog and deterministic, explicit cast identity selection.

Only trusted local checkout code runs. Model-facing output excludes source code,
full definitions and paths. No provider, renderer or dependency mutation.
"""
from __future__ import annotations
import copy
import ast
import os
from pathlib import Path
import subprocess
from .config import AetherError,Settings
from .project_schema import canonical,decode,sha,ident,digest,fields,text,ids
from . import schema as S
from .foundry import validate_pin,costume_pin,validate_environment

MAX_CATALOG=8*1024*1024
MAX_CANDIDATES=32
LANGUAGES=("en-us","en-gb")


def _run(args,root,timeout=30,input=None):
    try:
        p=subprocess.run(args,cwd=root,input=input,capture_output=True,timeout=timeout,check=True)
    except (OSError,subprocess.SubprocessError) as e:
        raise AetherError("ACE catalog command failed: "+type(e).__name__) from None
    if len(p.stdout)>MAX_CATALOG:
        raise AetherError("ACE catalog output limit")
    return p.stdout


def load_catalog(settings=None,*,variants=()):
    s=settings or Settings(offline=True)
    root=s.require_char_root()
    if root.is_symlink():
        raise AetherError("unsafe ACE root")
    head=_run(["git","rev-parse","HEAD"],root).decode("ascii").strip()
    if head!=s.char_commit_pinned:
        raise AetherError("ACE_PIN_MISMATCH")
    # Reject relevant tracked modifications and untracked executable inputs.
    relevant=["foundry","runtime","characters","dist","vendor","configs","tools","package.json"]
    if _run(["git","status","--porcelain","--untracked-files=all","--",*relevant],root):
        raise AetherError("ACE_DIRTY")
    requests=validate_variants(list(variants))
    raw=_run(["node",str(Path(__file__).with_name("cast_catalog.mjs")),str(root)],root,90,
             input=canonical(requests))
    value=decode(raw,MAX_CATALOG)
    # The rig registry is broader than Studio's admitted world bridge. Recover
    # its actual declarative guard without importing/executing Python code.
    bridge=(root/"tools/scenelib/world.py").read_bytes()
    pinned=_run(["git","show","HEAD:tools/scenelib/world.py"],root)
    value["production"]=world_admission(bridge,pinned)
    catalog=Catalog(value,head)
    catalog.source_root=root  # trusted execution handle, never serialized/model-facing
    return catalog


def world_admission(bridge: bytes,pinned: bytes) -> dict:
    """Portable source contract; A separately fingerprints executed bytes.

    Git for Windows can materialize CRLF for a pinned LF Python blob. Only that
    text checkout normalization is equivalent; all other source edits fail.
    """
    if len(bridge)>MAX_CATALOG:
        raise AetherError("WORLD_ADAPTER_LIMIT")
    normalized=bridge.replace(b"\r\n",b"\n")
    if normalized!=pinned:
        raise AetherError("WORLD_ADAPTER_SOURCE_MISMATCH")
    try:
        tree=ast.parse(bridge.decode("utf-8"))
        admissions=[n.comparators[0] for n in ast.walk(tree) if isinstance(n,ast.Compare) and
                    isinstance(n.left,ast.Name) and n.left.id=="action" and len(n.ops)==1 and
                    isinstance(n.ops[0],ast.NotIn) and len(n.comparators)==1 and
                    isinstance(n.comparators[0],ast.Tuple)]
        if len(admissions)!=1 or not all(isinstance(n,ast.Constant) and type(n.value) is str for n in admissions[0].elts):
            raise AetherError("WORLD_ADAPTER_ADMISSION_UNKNOWN")
        actions=[n.value for n in admissions[0].elts]
    except (SyntaxError,UnicodeError):
        raise AetherError("WORLD_ADAPTER_ADMISSION_UNKNOWN") from None
    return {"native_world_actions":actions,"world_adapter_sha256":sha(pinned)}


def validate_variants(requests):
    for row in S.arr(requests,"native variants",max_len=24):
        S.obj(row,"native variant",required={"mode"})
        if row["mode"]=="seeded":
            fields(row,"mode seed character_id label","seeded variant")
            S.integer(row["seed"],"variant seed",lo=0,hi=2**32-1)
            ident(row["character_id"],"variant identity")
            if not row["character_id"].startswith("ace_"):
                raise AetherError("VARIANT_ID_NAMESPACE")
            text(row["label"],"variant label",128)
        elif row["mode"] in ("wardrobe","visual"):
            fields(row,"mode base_sha256 "+("wardrobe" if row["mode"]=="wardrobe" else "selection"),"appearance variant")
            digest(row["base_sha256"],"variant base")
            S.obj(row.get("wardrobe",row.get("selection")),"native variant data")
        else:
            raise AetherError("VARIANT_MODE_UNSUPPORTED")
        canonical(row)
    return requests


def _names(values,path):
    a=S.arr(values,path,max_len=512)
    result=[]
    for v in a:
        S.string(v,path,min_len=1,max_len=128)
        if not v.isascii() or not v.replace("_","").replace("-","").isalnum():
            raise AetherError("invalid catalog capability name")
        result.append(v)
    if len(set(result))!=len(result):
        raise AetherError("duplicate catalog capability")
    return result


class Catalog:
    def __init__(self,value,commit):
        S.string(commit,"ACE commit",min_len=40,max_len=40)
        if any(c not in "0123456789abcdef" for c in commit):
            raise AetherError("invalid ACE commit")
        S.obj(value,"ACE catalog",required=set("schema_version characters environments props cameras wardrobe".split()),
              allowed=set("schema_version characters environments props cameras wardrobe production".split()))
        if type(value["schema_version"]) is not int or value["schema_version"]!=1:
            raise AetherError("unsupported ACE catalog")
        self.commit=commit
        self.raw=copy.deepcopy(value)
        self.characters={}
        for row in S.arr(value["characters"],"characters",min_len=1,max_len=256):
            fields(row,"pin species actions tags slots speech label","catalog actor")
            pin=validate_pin(row["pin"],"catalog pin")
            k=pin["digest"]
            if k in self.characters:
                raise AetherError("duplicate ACE definition digest")
            for key in ("actions","tags","slots"):
                # Acting tags can contain ordinary prose/hyphens, unlike action IDs.
                if key=="tags":
                    for tag in S.arr(row[key],key,max_len=128):
                        text(tag,key,128)
                else:
                    _names(row[key],key)
            ident(row["species"],"species")
            S.boolean(row["speech"],"speech")
            if pin["kind"] in ("species","mechanical") and row["speech"]:
                raise AetherError("unsupported non-human speech")
            text(row["label"],"label",256)
            self.characters[k]=copy.deepcopy(row)
        self.environments=self._index(value["environments"],"environments")
        self.props=self._index(value["props"],"props")
        self.cameras=self._index(value["cameras"],"cameras")
        self.wardrobe=self._index(value["wardrobe"],"wardrobe")
        self.production=copy.deepcopy(value.get("production",{}))
        if self.production:
            fields(self.production,"native_world_actions world_adapter_sha256","production admissions")
            _names(self.production["native_world_actions"],"native world actions")
            digest(self.production["world_adapter_sha256"],"world adapter digest")
        self.sha256=sha(canonical(value,MAX_CATALOG))

    @staticmethod
    def _index(rows,name):
        out={}
        for row in S.arr(rows,name,max_len=1024):
            S.obj(row,name,required={"id"})
            k=ident(row["id"],name)
            if k in out:
                raise AetherError("duplicate "+name+" ID")
            out[k]=copy.deepcopy(row)
        return out

    def select(self,*,species,actions,speech,identity=None,preferences=(),used=(),limit=8,scene_mode="catalog"):
        ident(species,"required species")
        required=set(_names(actions,"required actions"))
        S.boolean(speech,"speech")
        if identity is not None:
            ident(identity,"required identity")
        S.integer(limit,"candidate limit",lo=1,hi=MAX_CANDIDATES)
        if scene_mode not in ("catalog","flat","native-world"):
            raise AetherError("SCENE_MODE_UNSUPPORTED")
        preferred=set(preferences)
        occupied=set(used)
        candidates=[]
        for k,r in self.characters.items():
            p=r["pin"]
            if scene_mode=="flat" and p["kind"]=="mechanical":
                continue
            available=self.actions(r,scene_mode)
            if r["species"]!=species or not required<=set(available) or (speech and not r["speech"]):
                continue
            if identity is not None and p["characterId"]!=identity:
                continue
            # Hard requirements first. Prefer unused stable identity, then tags,
            # then stable lexical identity/kind/digest. No model-supplied scores.
            score=(p["characterId"] in occupied,-len(preferred&set(r["tags"])),p["characterId"],p["kind"],k)
            candidates.append((score,{"ace_id":p["characterId"],"definition_sha256":k,
                "kind":p["kind"],"species":r["species"],"label":r["label"],
                "actions":available,"slots":list(r["slots"]),"speech":r["speech"],"tags":list(r["tags"])}))
        if not candidates:
            return {"status":"MISSING_CAPABILITY","species":species,"actions":sorted(required),
                    "speech":speech,"identity":identity,"candidates":[]}
        return {"status":"MATCH","candidates":[v for _,v in sorted(candidates,key=lambda x:x[0])[:limit]]}

    def actions(self,row,scene_mode):
        if scene_mode=="native-world" and row["pin"]["kind"]!="mechanical":
            if not self.production:
                raise AetherError("WORLD_ADAPTER_ADMISSION_UNKNOWN")
            return sorted(set(row["actions"])&set(self.production["native_world_actions"]))
        if scene_mode=="flat" and row["pin"]["kind"]=="mechanical":
            return []
        return list(row["actions"])

    def environment(self,selection,*,marks,props):
        env=validate_environment(selection,"environment selection")
        row=self.environments.get(env["id"])
        if row is None or row["assetDigest"]!=env["assetDigest"] or env["aspect"] not in row["aspects"] or env["lighting"] not in row["lighting"]:
            raise AetherError("ENVIRONMENT_CAPABILITY_MISSING")
        m=ids(marks,"marks")
        p=ids(props,"props")
        if not set(m)<=set(row["marks"]):
            raise AetherError("ANCHOR_MISSING")
        if not set(p)<=set(row["propIds"]) or not set(p)<=set(self.props):
            raise AetherError("PROP_MISSING")
        return {"selection":copy.deepcopy(env),"marks":m,"props":p,
                "geometry_status":"COMPILER_VALIDATION_REQUIRED"}


def lock_cast(catalog,choices,installed_voices,voice_engine):
    """Lock selected actual pins and installed voices; no substitution."""
    voices=set(_names(installed_voices,"installed voices"))
    S.obj(voice_engine,"voice engine")
    engine_hash=sha(canonical(voice_engine))
    result=[]
    actors=set()
    used_voices=set()
    native_identities={}
    warnings=[]
    for c in S.arr(choices,"cast",min_len=1,max_len=24):
        fields(c,"id definition_sha256 voice language speed","cast choice")
        who=ident(c["id"],"story actor")
        if who in actors:
            raise AetherError("DUPLICATE_CAST")
        actors.add(who)
        k=digest(c["definition_sha256"],"definition digest")
        r=catalog.characters.get(k)
        if r is None:
            raise AetherError("MISSING_CAPABILITY")
        native_id=r["pin"]["characterId"]
        if native_id in native_identities and native_identities[native_id]!=k:
            raise AetherError("ACE_IDENTITY_CONFLICT")
        native_identities[native_id]=k
        voice=c["voice"]
        if voice is not None:
            ident(voice,"voice")
            if not r["speech"] or voice not in voices:
                raise AetherError("VOICE_UNAVAILABLE")
            if c["language"] not in LANGUAGES:
                raise AetherError("LANGUAGE_UNSUPPORTED")
            S.number(c["speed"],"speech rate",lo=.5,hi=2)
            if voice in used_voices:
                warnings.append({"code":"VOICE_COLLISION","actor":who})
            used_voices.add(voice)
        elif c["language"] is not None or c["speed"] is not None:
            raise AetherError("SILENT_VOICE_FIELDS")
        body={"id":who,"ace_commit":catalog.commit,"catalog_sha256":catalog.sha256,
              "pin":copy.deepcopy(r["pin"]),"voice":voice,"language":c["language"],"speed":c["speed"],
              "voice_engine_sha256":engine_hash if voice is not None else None}
        result.append(body|{"identity_sha256":sha(canonical(body))})
    return {"schema_version":1,"actors":result,"warnings":warnings}


def validate_locked(catalog,lock,installed_voices,voice_engine):
    fields(lock,"schema_version actors warnings","cast lock")
    if type(lock["schema_version"]) is not int or lock["schema_version"]!=1:
        raise AetherError("CAST_VERSION")
    rows=S.arr(lock["actors"],"cast actors",min_len=1,max_len=24)
    for r in rows:
        validate_actor(catalog,r)
    choices=[{"id":r["id"],"definition_sha256":r["pin"]["digest"],"voice":r["voice"],
              "language":r["language"],"speed":r["speed"]} for r in lock["actors"]]
    if lock_cast(catalog,choices,installed_voices,voice_engine)!=lock:
        raise AetherError("IDENTITY_DRIFT")
    return lock


def validate_actor(catalog,actor):
    fields(actor,"id ace_commit catalog_sha256 pin voice language speed voice_engine_sha256 identity_sha256","cast actor")
    ident(actor["id"],"story actor")
    pin=validate_pin(actor["pin"],"actor pin")
    row=catalog.characters.get(pin["digest"])
    body={k:v for k,v in actor.items() if k!="identity_sha256"}
    if (row is None or pin!=row["pin"] or actor["ace_commit"]!=catalog.commit or
        actor["catalog_sha256"]!=catalog.sha256 or sha(canonical(body))!=actor["identity_sha256"]):
        raise AetherError("IDENTITY_DRIFT")
    return row


def validate_appearance(catalog,actor,appearance,actions,speech=False):
    """Scene receipt checks identity and approved costume without new rig synthesis."""
    fields(appearance,"identity_sha256 costume","appearance")
    r=validate_actor(catalog,actor)
    S.boolean(speech,"scene speech")
    if appearance["identity_sha256"]!=actor["identity_sha256"]:
        raise AetherError("IDENTITY_DRIFT")
    if not set(_names(actions,"scene actions"))<=set(r["actions"]):
        raise AetherError("ACTION_UNSUPPORTED")
    if speech and (not actor["voice"] or not r["speech"]):
        raise AetherError("VOICE_UNAVAILABLE")
    costume=appearance["costume"]
    if costume is not None:
        # First slice admits only catalog pins. Arbitrary validated variants
        # need separate native parameter admission, not merely a valid digest.
        approved=catalog.characters.get(costume.get("digest")) if isinstance(costume,dict) else None
        if approved is None or approved["pin"]!=costume:
            raise AetherError("COSTUME_NOT_IN_CATALOG")
        costume_pin(actor["pin"],costume,"scene costume")
    return {"identity_sha256":actor["identity_sha256"],"appearance_sha256":(costume or actor["pin"])["digest"]}
