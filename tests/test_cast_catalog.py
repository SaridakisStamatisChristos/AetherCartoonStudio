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
