"""Exact pinned C5 native checks; optional one-film CPU media qualification.

No creative providers. All generated media stays beneath a new caller-selected
scratch root. Public evidence excludes personal paths and raw tool logs.
"""
from __future__ import annotations

import argparse
import copy
import os
from pathlib import Path
import platform
import subprocess
import time

from aethercartoon.cast_catalog import load_catalog, lock_cast, validate_appearance, validate_locked
from aethercartoon.cast_project import preview_voice, commit_cast
from aethercartoon.cast_scenes import bind_scene
from aethercartoon.config import AetherError, Settings
from aethercartoon.project_schema import canonical, sha
from aethercartoon.project_store import ProjectStore, write_new


def native_checks(settings):
    base=load_catalog(settings)
    amira=next(r for r in base.characters.values() if r["pin"]["characterId"]=="ace_b7_amira" and r["pin"]["kind"]=="core")
    wardrobe=copy.deepcopy(amira["pin"]["definition"]["wardrobe"])
    wardrobe["outfitId"]="hoodie"
    variants=[{"mode":"seeded","seed":25,"character_id":"ace_c5_seeded","label":"River"},
              {"mode":"wardrobe","base_sha256":amira["pin"]["digest"],"wardrobe":wardrobe}]
    clothing=next(r for r in base.wardrobe.values() if r["kind"]=="clothing" and r["id"]=="field_jacket")
    variants.append({"mode":"visual","base_sha256":amira["pin"]["digest"],
                     "selection":{"schemaVersion":1,"hair":None,"face":None,"expression":None,
                                  "clothing":{"id":clothing["id"],"digest":clothing["digest"]},"accessories":[]}})
    catalog=load_catalog(settings,variants=variants)
    repeated=load_catalog(settings,variants=variants)
    if catalog.sha256!=repeated.sha256:
        raise AetherError("C5_VARIANT_NONDETERMINISM")
    from aethercartoon.foundry import costume_pin
    costume=list(catalog.characters.values())[-1]["pin"]
    costume_pin(amira["pin"],costume,"qualification costume")
    # Native validators, not only Python grammar, must reject plausible bad data.
    bad=copy.deepcopy(variants[1]);bad["wardrobe"]["outfitId"]="unregistered_outfit"
    try:
        load_catalog(settings,variants=[bad])
    except AetherError:
        pass
    else:
        raise AetherError("C5_INVALID_NATIVE_VARIANT_ACCEPTED")
    expected={"ace_b7_amira","ace_b8_fern","ace_b82_atlas","ace_b82_beacon"}
    if not expected<={r["pin"]["characterId"] for r in base.characters.values()}:
        raise AetherError("C5_REQUIRED_PINNED_IDENTITIES_MISSING")
    if base.select(species="red_fox",actions=["givePaw"],speech=False,scene_mode="native-world")["status"]!="MISSING_CAPABILITY":
        raise AetherError("C5_WORLD_ACTION_OVERCLAIM")
    return catalog, variants, costume, {"base_catalog_sha256":base.sha256,"catalog_sha256":catalog.sha256,
        "ace_commit":catalog.commit,"characters":len(catalog.characters),"variants":variants,
        "deterministic_native_variants":"PASS","invalid_native_variant":"REJECTED",
        "world_action_negative_control":"REJECTED","production_admissions":base.production}


def media_checks(settings,catalog,variants,costume,work):
    from aethercartoon.tts import SpeechEngine
    from aethercartoon import screenplay
    from aethercartoon.pipeline import Producer
    from aethercartoon.util import sha256_file
    from aethercartoon.verify import status_of
    engine=SpeechEngine(settings)
    identity=engine.identity()
    if any(identity[k]!=settings.lock["kokoro"][name]["sha256"] for k,name in
           [("model_sha256","model"),("voices_sha256","voices")]):
        raise AetherError("C5_VOICE_ENGINE_PIN_MISMATCH")
    def row(cid):
        return next(r for r in catalog.characters.values() if r["pin"]["characterId"]==cid and
                    r["pin"]["kind"] in ("core","species"))
    selections=[("amira",row("ace_b7_amira"),"af_heart"),("river",row("ace_c5_seeded"),"am_puck"),
                ("fern",row("ace_b8_fern"),None)]
    choices=[{"id":who,"definition_sha256":r["pin"]["digest"],"voice":voice,
              "language":"en-us" if voice else None,"speed":1 if voice else None} for who,r,voice in selections]
    lock=lock_cast(catalog,choices,engine.voices(),identity)
    project=ProjectStore.init(work/"project","c5-qualification")
    cast_head=commit_cast(project,catalog,lock,engine.voices(),identity,None,variants=variants)
    previews=[]
    for who in ("amira","river"):
        previews.append(preview_voice(catalog,lock,who,"Hello, Fern. Shall we explore the garden?",work/("voice-"+who),engine))
    # Same exact request reuses the A validated speech cache.
    warm=preview_voice(catalog,lock,"amira","Hello, Fern. Shall we explore the garden?",work/"voice-warm",engine)
    if not warm["cached"] or warm["audio_sha256"]!=previews[0]["audio_sha256"]:
        raise AetherError("C5_VOICE_CACHE_MISMATCH")
    by_id={a["id"]:a for a in lock["actors"]}
    bindings=[]
    scenes=[]
    for index,environment in enumerate(("park","home")):
        env=catalog.environments[environment]
        selection={"schemaVersion":1,"id":environment,"assetDigest":env["assetDigest"],"aspect":"16:9","lighting":"day"}
        placements=[{"id":who,"appearance":{"identity_sha256":by_id[who]["identity_sha256"],
                         "costume":costume if who=="amira" and index==1 else None},
                     "actions":["express"] if who=="fern" else ["wave"],"speech":who!="fern",
                     "mark":mark,"height":150 if who=="fern" else 260}
                    for who,mark in [("amira","center"),("river","partner"),("fern","interaction")]]
        request={"id":"scene-"+str(index+1),"environment":selection,"actors":placements,"props":[]}
        bindings.append(bind_scene(catalog,lock,request,engine.voices(),identity))
        scenes.append({"id":request["id"],"foundryEnvironment":selection,"captions":True,
            "characters":[{"name":p["id"],"mark":p["mark"],**({"costume":costume} if p["appearance"]["costume"] else {})}
                          for p in placements],
            "script":[{"who":"amira","say":"Hello, Fern. Shall we explore the garden?" if index==0 else "We are home, Fern. Thank you for exploring.","do":["wave"]},
                      {"who":"fern","do":[["express","happy",1]]},
                      {"who":"river","say":"Fern found the path. Let us follow together." if index==0 else "The same friends will return for another adventure.","do":["wave"]}]})
    # Negative controls are bound to real pins, never fabricated rendered media.
    tampered=copy.deepcopy(lock);tampered["actors"][0]["voice"]="am_puck"
    try:
        validate_locked(catalog,tampered,engine.voices(),identity)
    except AetherError:
        pass
    else:
        raise AetherError("C5_IDENTITY_DRIFT_ACCEPTED")
    library={who:{"foundry":r["pin"],"height":150 if who=="fern" else 260,
                  **({"voice":voice,"speed":1,"lang":"en-us"} if voice else {})} for who,r,voice in selections}
    document={"id":"c5-native-preview","canvas":{"width":1280,"height":720},
              "output":{"width":1920,"height":1080,"fps":24,"quality":"standard","lipsync":"rhubarb"},
              "transition":{"kind":"fade","duration":0.4},"scenes":scenes}
    write_new(work/"screenplay.json",canonical(document))
    write_new(work/"cast-lock.json",canonical(lock))
    write_new(work/"bindings.json",canonical(bindings))
    film=Producer(settings).produce(screenplay.parse(document,settings,source=work/"screenplay.json",library=library),work/"film")
    verified=film["published"]["state"]=="verified" and status_of(film["verification"])=="PASS"
    generation=work/"film"/film["published"]["generation"]
    return {"cast_revision":cast_head,"cast_sha256":sha(canonical(lock)),"bindings_sha256":sha(canonical(bindings)),
            "voice_previews":previews,"warm_voice_cache":"PASS","identity_drift_control":"REJECTED",
            "film_sha256":sha256_file(generation/"film.mp4"),"manifest_sha256":sha256_file(generation/"manifest.json"),
            "verification":film["verification"],"film_generation":film["published"]["generation"],
            "media_status":"PASS" if verified else "FAIL","publication_state":film["published"]["state"],
            "editorial_status":"UNVERIFIED","rendered_films":1}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("destination",type=Path)
    ap.add_argument("--ace-root",type=Path)
    ap.add_argument("--render",action="store_true",help="one actual CPU film plus local voice samples")
    args=ap.parse_args()
    work=args.destination.absolute()
    work.mkdir(parents=True,exist_ok=False)
    settings=Settings(offline=True,cache_dir=work/"cache",build_dir=work/"build",output_dir=work/"outputs",
                      **({"char_root":args.ace_root} if args.ace_root else {}))
    start=time.monotonic()
    catalog,variants,costume,report=native_checks(settings)
    report.update({"schema_version":1,"studio_head":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                   "platform":platform.system(),"python":platform.python_version(),"creative_provider_calls":0,
                   "network_boundary":"offline configuration; isolation requires external OS enforcement",
                   "rendered_films":0,"media_status":"UNVERIFIED"})
    if args.render:
        try:
            report.update(media_checks(settings,catalog,variants,costume,work))
        except Exception as exc:
            # Preserve native report and failure classification without leaking
            # private tool paths/messages into the public evidence artifact.
            report.update({"media_status":"FAIL","failure_class":type(exc).__name__,
                           "elapsed_seconds":round(time.monotonic()-start,3)})
            write_new(work/"c5-evidence.json",canonical(report,8*1024*1024))
            raise
    report["elapsed_seconds"]=round(time.monotonic()-start,3)
    # A reports can contain source paths. Public record keeps only status and
    # gate outcomes; complete private logs remain in the caller's scratch root.
    if "verification" in report:
        checks=report.pop("verification")
        write_new(work/"verification-private.json",canonical(checks,8*1024*1024))
        report["verification_sha256"]=sha(canonical(checks,8*1024*1024))
        report["verification_status"]=checks["status"]
        report["verification_checks"]={k:v["status"] for k,v in checks["checks"].items()}
    write_new(work/"c5-evidence.json",canonical(report,8*1024*1024))
    print("C5 native checks PASS; films:",report["rendered_films"],"media:",report["media_status"])
    if report["media_status"]=="FAIL":
        raise AetherError("C5_FILM_NOT_VERIFIED")


if __name__=="__main__":
    main()
