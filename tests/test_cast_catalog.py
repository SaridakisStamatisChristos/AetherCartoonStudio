"""C5 deterministic requirements/identity tests using explicitly synthetic catalog rows."""
import copy
import pytest
from aethercartoon.config import AetherError
from aethercartoon.foundry import definition_digest
from aethercartoon.cast_catalog import Catalog,lock_cast,validate_locked,validate_appearance


def actor(cid,species="human",actions=("idle","walk"),tags=("adult",)):
    definition={"characterId":cid,"revision":1,"family":"human","species":species,"seed":3}
    return {"pin":{"kind":"core","characterId":cid,"revision":1,"definition":definition,
                   "digest":definition_digest(definition,"fixture")},
            "species":species,"actions":list(actions),"tags":list(tags),"slots":["hands"],"speech":True,"label":cid}


def fixture():
    rows=[actor("ace_alpha",tags=("adult",)),actor("ace_beta",tags=("medic",))]
    return Catalog({"schema_version":1,"characters":rows,"environments":[{"id":"park","assetDigest":"a"*64,
        "aspects":["16:9"],"lighting":["day"],"marks":["center"],"propIds":["bench"]}],
        "props":[{"id":"bench"}],"cameras":[],"wardrobe":[]},"b"*40)


def choice(c,who="mia",voice="af_heart"):
    k=next(iter(c.characters))
    return {"id":who,"definition_sha256":k,"voice":voice,
            "language":"en-us" if voice else None,"speed":1 if voice else None}


def test_rank_is_deterministic_and_requirements_first():
    c=fixture()
    q=c.select(species="human",actions=["walk"],speech=True,preferences=["medic"])
    assert q["candidates"][0]["ace_id"]=="ace_beta"
    q=c.select(species="human",actions=["walk"],speech=True,preferences=["medic"],used=["ace_beta"])
    assert q["candidates"][0]["ace_id"]=="ace_alpha"
    assert c.select(species="human",actions=["fly"],speech=True)["status"]=="MISSING_CAPABILITY"
    assert c.select(species="human",actions=[],speech=True,identity="ace_unknown")["candidates"]==[]


def test_cast_identity_lock_and_scene_drift():
    c=fixture()
    lock=lock_cast(c,[choice(c)],["af_heart"],{"model":"fixture"})
    assert validate_locked(c,lock,["af_heart"],{"model":"fixture"})==lock
    a=lock["actors"][0]
    appearance={"identity_sha256":a["identity_sha256"],"costume":None}
    assert validate_appearance(c,a,appearance,["walk"],True)["appearance_sha256"]==a["pin"]["digest"]
    with pytest.raises(AetherError,match="ACTION_UNSUPPORTED"):
        validate_appearance(c,a,appearance,["fly"])
    with pytest.raises(AetherError,match="IDENTITY_DRIFT"):
        validate_locked(c,lock,["af_heart"],{"model":"changed"})
    with pytest.raises(AetherError,match="IDENTITY_DRIFT"):
        validate_appearance(c,a,dict(appearance,identity_sha256="0"*64),["walk"])
    changed=copy.deepcopy(lock)
    changed["actors"][0]["speed"]=1.2
    with pytest.raises(AetherError,match="IDENTITY_DRIFT"):
        validate_locked(c,changed,["af_heart"],{"model":"fixture"})


def test_voice_and_duplicate_constraints():
    c=fixture()
    with pytest.raises(AetherError,match="VOICE_UNAVAILABLE"):
        lock_cast(c,[choice(c,voice="missing")],["af_heart"],{})
    x=choice(c)
    with pytest.raises(AetherError,match="DUPLICATE_CAST"):
        lock_cast(c,[x,x],["af_heart"],{})
    x["language"]="el"
    with pytest.raises(AetherError,match="LANGUAGE_UNSUPPORTED"):
        lock_cast(c,[x],["af_heart"],{})
    result=lock_cast(c,[choice(c),choice(c,"sam")],["af_heart"],{})
    assert result["warnings"]==[{"code":"VOICE_COLLISION","actor":"sam"}]


def test_environment_catalog_constraints():
    c=fixture()
    p={"schemaVersion":1,"id":"park","assetDigest":"a"*64,"aspect":"16:9","lighting":"day"}
    assert c.environment(p,marks=["center"],props=["bench"])["geometry_status"]=="COMPILER_VALIDATION_REQUIRED"
    with pytest.raises(AetherError,match="ANCHOR_MISSING"):
        c.environment(p,marks=["missing"],props=[])
    with pytest.raises(AetherError,match="PROP_MISSING"):
        c.environment(p,marks=["center"],props=["missing"])
    with pytest.raises(AetherError,match="ENVIRONMENT_CAPABILITY_MISSING"):
        c.environment(dict(p,assetDigest="c"*64),marks=[],props=[])


def test_scene_cannot_accept_tampered_actor_receipt():
    c=fixture()
    a=lock_cast(c,[choice(c)],["af_heart"],{})["actors"][0]
    appearance={"identity_sha256":a["identity_sha256"],"costume":None}
    a["voice"]="am_puck"
    with pytest.raises(AetherError,match="IDENTITY_DRIFT"):
        validate_appearance(c,a,appearance,[],True)


@pytest.mark.parametrize("value",[None,[],{"schema_version":1,"actors":[None],"warnings":[]}])
def test_malformed_lock_has_boundary_error(value):
    with pytest.raises(AetherError):
        validate_locked(fixture(),value,["af_heart"],{})


def test_native_variant_data_grammar_rejects_code_and_boundaries():
    from aethercartoon.cast_catalog import validate_variants
    good={"mode":"seeded","seed":0,"character_id":"ace_fixture","label":"Fixture"}
    assert validate_variants([good])==[good]
    for row in [dict(good,seed=True),dict(good,seed=2**32),dict(good,command="whoami"),
                dict(good,character_id="../escape"),{"mode":"code","source":"evil()"}]:
        with pytest.raises(AetherError):
            validate_variants([row])


def test_project_cast_edit_requires_explicit_change_and_reapproval(tmp_path):
    from aethercartoon.cast_project import commit_cast
    from aethercartoon.project_store import ProjectStore
    c=fixture()
    p=ProjectStore.init(tmp_path/"project","demo")
    voices=["af_heart","am_puck"]
    lock=lock_cast(c,[choice(c)],voices,{})
    first=commit_cast(p,c,lock,voices,{},None)
    artifact=p.inspect()["revision"]["artifacts"]["cast:cast"]
    p.approve(first,artifact,"v1","owner","reviewed")
    changed=lock_cast(c,[choice(c,voice="am_puck")],voices,{})
    with pytest.raises(AetherError):
        commit_cast(p,c,changed,voices,{},first)
    assert p.inspect()["head"]==first
    second=commit_cast(p,c,changed,voices,{},first,change_reason="Owner recast voice")
    assert second!=first
    with p.transaction(False) as db:
        assert db.execute("SELECT count(*) FROM approvals WHERE revision=?",(second,)).fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM approvals WHERE revision=?",(first,)).fetchone()[0]==1


def scene_catalog():
    v=fixture().raw
    v["production"]={"native_world_actions":["idle","walk"],"world_adapter_sha256":"d"*64}
    v["environments"][0]["marks"]=["center","partner","seat"]
    v["environments"][0]["geometry"]={"marks":[{"id":"center","x":0,"z":0},
        {"id":"partner","x":100,"z":0},{"id":"seat","x":10,"z":0}],
        "objects":[{"id":"bench-instance","prop":"bench","x":0,"z":-100}]}
    v["props"][0].update(assetDigest="c"*64,anchor=[0,20,0],geometry={"w":40,"depth":20,"h":20})
    return Catalog(v,"b"*40)


def scene_fixture(c,lock):
    return {"id":"s1","environment":{"schemaVersion":1,"id":"park","assetDigest":"a"*64,
        "aspect":"16:9","lighting":"day"},"actors":[{"id":a["id"],
        "appearance":{"identity_sha256":a["identity_sha256"],"costume":None},
        "mark":m,"height":200,"actions":["idle"],"speech":True}
        for a,m in zip(lock["actors"],["center","partner"])],"props":[
        {"instance_id":"bench-instance","prop_id":"bench","asset_sha256":"c"*64,
         "anchor":[0,20,0],"access":"scenery"}]}


def test_scene_binding_ground_clearance_prop_anchor_and_access():
    from aethercartoon.cast_scenes import bind_scene
    c=scene_catalog()
    lock=lock_cast(c,[choice(c),choice(c,"sam")],["af_heart"],{})
    scene=scene_fixture(c,lock)
    assert bind_scene(c,lock,scene,["af_heart"],{})["media_status"]=="UNVERIFIED"
    mutants=[("ACTOR_ANCHOR_COLLISION",lambda s:s["actors"][1].update(mark="seat")),
             ("PROP_ANCHOR_MISMATCH",lambda s:s["props"][0].update(anchor=[1,20,0])),
             ("PROP_ACTION_UNSUPPORTED",lambda s:s["props"][0].update(access="hold")),
             ("PROP_MISSING",lambda s:s["props"][0].update(instance_id="absent")),
             ("ACTION_UNSUPPORTED",lambda s:s["actors"][0].update(actions=["fly"]))]
    for code,mutate in mutants:
        bad=copy.deepcopy(scene);mutate(bad)
        with pytest.raises(AetherError,match=code):
            bind_scene(c,lock,bad,["af_heart"],{})


def test_scene_mode_intersects_declared_and_compiler_admitted_actions():
    from aethercartoon.cast_scenes import bind_scene
    c=scene_catalog()
    c.production["native_world_actions"]=["idle"]
    assert c.select(species="human",actions=["walk"],speech=True,scene_mode="native-world")["status"]=="MISSING_CAPABILITY"
    assert c.select(species="human",actions=["walk"],speech=True,scene_mode="flat")["status"]=="MATCH"
    assert c.select(species="human",actions=["idle"],speech=True,scene_mode="native-world")["candidates"][0]["actions"]==["idle"]
    lock=lock_cast(c,[choice(c)],["af_heart"],{})
    scene=scene_fixture(c,lock)
    scene["actors"][0]["actions"]=["walk"]
    with pytest.raises(AetherError,match="WORLD_ACTION_UNSUPPORTED"):
        bind_scene(c,lock,scene,["af_heart"],{})


def test_pinned_world_admission_is_portable_but_never_accepts_source_edits():
    from aethercartoon.cast_catalog import world_admission
    source=b"if action not in ('idle','express'):\n    raise ValueError('unsupported')\n"
    expected=world_admission(source,source)
    assert world_admission(source.replace(b'\n',b'\r\n'),source)==expected
    with pytest.raises(AetherError,match="SOURCE_MISMATCH"):
        world_admission(source.replace(b"'idle'",b"'walk'"),source)
    with pytest.raises(AetherError,match="ADMISSION_UNKNOWN"):
        world_admission(b'pass\n',b'pass\n')


def test_distinct_story_actors_cannot_request_conflicting_ace_identity_revisions():
    value=fixture().raw
    alternative=actor("ace_alpha")
    alternative["pin"]["definition"]["seed"]=4
    alternative["pin"]["digest"]=definition_digest(alternative["pin"]["definition"],"alternative fixture")
    value["characters"].append(alternative)
    c=Catalog(value,"b"*40)
    second=choice(c,"sam")
    second["definition_sha256"]=alternative["pin"]["digest"]
    with pytest.raises(AetherError,match="ACE_IDENTITY_CONFLICT"):
        lock_cast(c,[choice(c),second],["af_heart"],{})
