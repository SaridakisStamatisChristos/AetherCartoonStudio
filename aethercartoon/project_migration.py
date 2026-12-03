"""Explicit non-destructive migration of an existing A screenplay into C1."""
from __future__ import annotations
import base64
from pathlib import Path

from .config import AetherError, Settings
from .project_schema import Artifact, decode, canonical, sha, ident
from .project_store import read_limited, write_new
from . import screenplay

# Inline original bytes are bounded and preserved byte-for-byte, including whitespace.
MAX_LEGACY = 256 * 1024


def migrate(source, destination, project_id, artifact_id, revision):
    source, destination = Path(source), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise AetherError("migration destination exists")
    raw=read_limited(source,MAX_LEGACY)
    document=decode(raw)
    if not isinstance(document,dict) or "library" in document:
        raise AetherError("migration supports A screenplays using the bundled cast only")
    screenplay.parse(document,None,library=screenplay.load_library(Settings()))
    a={"schema_version":1,"project_id":ident(project_id,"project_id"),"kind":"screenplay",
       "id":ident(artifact_id,"artifact_id"),"revision":revision,
       "data":{"document":document,"compiler_version":"legacy-a-import"},
       "extensions":{"migration":{"source_format":"a-screenplay-json","source_sha256":sha(raw),
                                  "original_base64":base64.b64encode(raw).decode("ascii")}}}
    artifact=Artifact.parse(a)
    write_new(destination,artifact.raw)
    return artifact.sha256


def restore(source, destination):
    destination=Path(destination)
    if destination.exists() or destination.is_symlink():
        raise AetherError("restore destination exists")
    a=Artifact.parse(decode(read_limited(Path(source),2*1024*1024)))
    value=decode(a.raw)
    try:
        m=value["extensions"]["migration"]
        raw=base64.b64decode(m["original_base64"],validate=True)
        if len(raw)>MAX_LEGACY or sha(raw)!=m["source_sha256"] or canonical(decode(raw))!=canonical(value["data"]["document"]):
            raise ValueError("migration digest/content mismatch")
    except (ValueError,TypeError,KeyError) as e:
        raise AetherError("invalid migration provenance") from e
    write_new(destination,raw)
    return sha(raw)
