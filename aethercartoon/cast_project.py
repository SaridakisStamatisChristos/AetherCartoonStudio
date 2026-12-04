"""C5 explicit cast revision and A-cache voice preview operations."""
from __future__ import annotations
from pathlib import Path

from .cast_catalog import validate_locked
from .config import AetherError
from .project_schema import canonical, decode, ident, sha, text
from .project_store import write_new, read_limited


def commit_cast(store, catalog, lock, voices, engine, expected_head, *, artifact_id="cast", variants=(), change_reason=None):
    validate_locked(catalog,lock,voices,engine)
    ident(artifact_id,"cast artifact ID")
    with store.transaction(False) as db:
        head=store.meta(db,"head") or None
        if head!=expected_head:
            raise AetherError("stale revision: inspect and explicitly rebase")
        prior=store._revision(db,head) if head else None
        number=prior["number"]+1 if prior else 1
        old={}
        if prior and "cast:"+artifact_id in prior["artifacts"]:
            art=store._object(prior["artifacts"]["cast:"+artifact_id])
            doc=decode(art.raw)
            old={r["id"]:r for r in doc.get("extensions",{}).get("casting",{}).get("lock",{}).get("actors",[])}
            if not old:
                raise AetherError("CAST_MIGRATION_REQUIRES_EXPLICIT_NEW_ARTIFACT_ID")
    new={r["id"]:r for r in lock["actors"]}
    changed=sorted(k for k in old if k not in new or old[k]["identity_sha256"]!=new[k]["identity_sha256"])
    if changed:
        text(change_reason,"explicit identity-change reason",2000)
    characters=[{"id":a["id"],"ace_id":a["pin"]["characterId"],"ace_version":str(a["pin"]["revision"]),
                 "ace_sha256":a["pin"]["digest"],"voice":a["voice"],"language":a["language"],
                 "speed":a["speed"],"wardrobe":{}} for a in lock["actors"]]
    value={"schema_version":1,"project_id":store.project_id,"kind":"cast","id":artifact_id,
           "revision":number,"data":{"characters":characters},
           "extensions":{"casting":{"lock":lock,"variant_requests":list(variants),
                      "changed_identities":changed,"change_reason":change_reason,
                      "approval_effect":"new exact revision requires reapproval"}}}
    return store.commit([value],expected_head)


def preview_voice(catalog, lock, actor_id, transcript, destination, engine):
    validate_locked(catalog,lock,engine.voices(),engine.identity())
    ident(actor_id,"preview actor")
    text(transcript,"preview text",2000)
    actor=next((a for a in lock["actors"] if a["id"]==actor_id),None)
    if actor is None or actor["voice"] is None:
        raise AetherError("VOICE_UNAVAILABLE")
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():
        raise AetherError("preview destination exists")
    clip=engine.speak(transcript,actor["voice"],actor["speed"],actor["language"])
    raw=read_limited(clip.path,64*1024*1024)
    receipt={"schema_version":1,"actor":actor_id,"identity_sha256":actor["identity_sha256"],
             "transcript":transcript,"pronunciation_hints":{},"pronunciation_support":"none; dialogue text unchanged",
             "speech_key":clip.key,"voice_engine":engine.identity(),"audio_sha256":sha(raw),
             "sample_rate":clip.sample_rate,"duration_seconds":clip.duration,"cached":clip.cached,
             "media_status":"VOICE_PREVIEW_ONLY"}
    destination.mkdir()
    write_new(destination/"voice.wav",raw)
    write_new(destination/"manifest.json",canonical(receipt))
    return receipt
