"""C5 scene bindings to pinned cast and native sets; no timing/camera solver."""
from __future__ import annotations

from .config import AetherError
from .project_schema import canonical, fields, ident, sha
from . import schema as S
from .cast_catalog import Catalog, validate_appearance, validate_locked


def bind_scene(catalog: Catalog, lock: dict, scene: dict, voices: list[str], engine: dict) -> dict:
    validate_locked(catalog, lock, voices, engine)
    fields(scene, "id environment actors props", "cast scene")
    ident(scene["id"], "scene ID")
    actors = {row["id"]:row for row in lock["actors"]}
    rows = S.arr(scene["actors"], "scene cast", min_len=1, max_len=24)
    env = catalog.environment(scene["environment"], marks=[r.get("mark") for r in rows if isinstance(r,dict)], props=[])
    geometry = catalog.environments[env["selection"]["id"]].get("geometry")
    if not isinstance(geometry, dict):
        raise AetherError("ENVIRONMENT_GEOMETRY_UNAVAILABLE")
    positions = {m["id"]:m for m in geometry["marks"]}
    seen, occupied, receipts = set(), [], []
    for row in rows:
        fields(row, "id appearance actions speech mark height", "scene actor")
        who = ident(row["id"], "scene actor ID")
        if who in seen or who not in actors:
            raise AetherError("SCENE_CAST_MISSING_OR_DUPLICATE")
        seen.add(who)
        if row["mark"] not in ("center", "partner", "seat", "interaction"):
            raise AetherError("ANCHOR_UNSUPPORTED_BY_STUDIO")
        actor = actors[who]
        receipt = validate_appearance(catalog, actor, row["appearance"], row["actions"], row["speech"])
        available=catalog.actions(catalog.characters[actor["pin"]["digest"]],"native-world")
        if not set(row["actions"])<=set(available):
            raise AetherError("WORLD_ACTION_UNSUPPORTED")
        S.number(row["height"], "actor height", lo=100, hi=300 if actor["pin"]["kind"]=="mechanical" else 350)
        point = positions[row["mark"]]
        # Native set's own clearance contract: 24 world units around a ground
        # anchor. This is placement clearance, not silhouette/animation proof.
        for prior in occupied:
            if (point["x"]-prior["x"])**2+(point["z"]-prior["z"])**2 < 48**2:
                raise AetherError("ACTOR_ANCHOR_COLLISION")
        for obj in geometry["objects"]:
            prop = catalog.props[obj["prop"]].get("geometry")
            if prop is None:
                raise AetherError("PROP_GEOMETRY_UNAVAILABLE")
            if abs(point["x"]-obj["x"]) < prop["w"]/2+24 and abs(point["z"]-obj["z"]) < prop["depth"]/2+24:
                raise AetherError("PROP_ANCHOR_COLLISION")
        occupied.append(point)
        receipts.append({"id":who, **receipt, "mark":row["mark"], "height":row["height"]})
    prop_receipts = []
    instances = {o["id"]:o for o in geometry["objects"]}
    prop_ids = set()
    for row in S.arr(scene["props"], "required props", max_len=64):
        fields(row, "instance_id prop_id asset_sha256 anchor access", "required prop")
        instance = ident(row["instance_id"], "prop instance")
        if instance in prop_ids:
            raise AetherError("DUPLICATE_PROP")
        prop_ids.add(instance)
        obj = instances.get(instance)
        if obj is None or obj["prop"] != row["prop_id"]:
            raise AetherError("PROP_MISSING")
        prop = catalog.props.get(row["prop_id"])
        if prop is None or prop["assetDigest"] != row["asset_sha256"]:
            raise AetherError("PROP_DIGEST_MISMATCH")
        anchor=S.arr(row["anchor"],"prop anchor",min_len=3,max_len=3)
        for coordinate in anchor:
            S.number(coordinate,"prop anchor coordinate",lo=-10000,hi=10000)
        if anchor != prop["anchor"]:
            raise AetherError("PROP_ANCHOR_MISMATCH")
        if row["access"] != "scenery":
            # Native scenery is not a portable handheld/action asset. Do not
            # infer reach/possession semantics from a convenient nearby anchor.
            raise AetherError("PROP_ACTION_UNSUPPORTED")
        prop_receipts.append(row)
    receipt = {"schema_version":1, "scene_id":scene["id"], "catalog_sha256":catalog.sha256,
               "cast_sha256":sha(canonical(lock)), "scene_sha256":sha(canonical(scene)),
               "environment":env["selection"], "actors":receipts, "props":prop_receipts,
               "placement":"native ground-anchor clearance only; rendered bounds required",
               "media_status":"UNVERIFIED"}
    return receipt
