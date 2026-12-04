"""C5 explicit local catalog operations. No creative calls or rendering."""
from pathlib import Path
import json
from .config import AetherError,Settings
from .project_schema import decode,canonical,MAX_BYTES,sha
from .project_store import read_limited,write_new
from .cast_catalog import load_catalog,lock_cast,validate_locked


def register(parser):
    sub=parser.add_subparsers(dest="cast_command",required=True)
    for name in ("catalog","select","lock","validate","bind-scene","commit","preview"):
        p=sub.add_parser(name)
        p.add_argument("--ace-root",type=Path)
        p.add_argument("--variants",type=Path,help="bounded native declarative requests, never source code")
        if name=="catalog":
            p.add_argument("destination",type=Path)
        elif name=="select":
            p.add_argument("species")
            p.add_argument("--actions",nargs="*",default=[])
            p.add_argument("--speech",action="store_true")
            p.add_argument("--identity")
            p.add_argument("--prefer",nargs="*",default=[])
            p.add_argument("--scene-mode",choices=("catalog","flat","native-world"),default="catalog")
        elif name=="lock":
            p.add_argument("choices",type=Path)
            p.add_argument("destination",type=Path)
        elif name=="validate":
            p.add_argument("lock",type=Path)
        else:
            p.add_argument("lock",type=Path)
            if name=="bind-scene":
                p.add_argument("scene",type=Path)
                p.add_argument("destination",type=Path)
            elif name=="commit":
                p.add_argument("root",type=Path)
                p.add_argument("--expected-head",required=True)
                p.add_argument("--artifact-id",default="cast")
                p.add_argument("--change-reason")
            else:
                p.add_argument("actor")
                p.add_argument("transcript")
                p.add_argument("destination",type=Path)
        p.set_defaults(fn=execute)


def execute(a):
    s=Settings(offline=True,**({"char_root":a.ace_root} if a.ace_root else {}))
    variants=decode(read_limited(a.variants,MAX_BYTES)) if a.variants else []
    if not isinstance(variants,list):
        raise AetherError("variants must be a list")
    c=load_catalog(s,variants=variants)
    if a.cast_command=="catalog":
        raw=canonical(c.raw,8*1024*1024)
        write_new(a.destination,raw)
        result={"ace_commit":c.commit,"sha256":c.sha256,"characters":len(c.characters)}
    elif a.cast_command=="select":
        result=c.select(species=a.species,actions=a.actions,speech=a.speech,identity=a.identity,preferences=a.prefer,scene_mode=a.scene_mode)
    else:
        from .tts import SpeechEngine
        engine=SpeechEngine(s)
        identity=engine.identity()
        if identity["model_sha256"]!=s.lock["kokoro"]["model"]["sha256"] or identity["voices_sha256"]!=s.lock["kokoro"]["voices"]["sha256"]:
            raise AetherError("VOICE_ENGINE_PIN_MISMATCH")
        voices=engine.voices()
        if a.cast_command=="lock":
            lock=lock_cast(c,decode(read_limited(a.choices,MAX_BYTES)),voices,identity)
            raw=canonical(lock)
            write_new(a.destination,raw)
            result={"sha256":sha(raw),"actors":len(lock["actors"]),"warnings":lock["warnings"]}
        else:
            lock=decode(read_limited(a.lock,MAX_BYTES))
            validate_locked(c,lock,voices,identity)
            if a.cast_command=="validate":
                result={"valid":True}
            elif a.cast_command=="bind-scene":
                from .cast_scenes import bind_scene
                result=bind_scene(c,lock,decode(read_limited(a.scene,MAX_BYTES)),voices,identity)
                write_new(a.destination,canonical(result))
            elif a.cast_command=="commit":
                from .cast_project import commit_cast
                from .project_store import ProjectStore
                result={"head":commit_cast(ProjectStore(a.root),c,lock,voices,identity,
                        None if a.expected_head=="none" else a.expected_head,
                        artifact_id=a.artifact_id,variants=variants,change_reason=a.change_reason)}
            else:
                from .cast_project import preview_voice
                result=preview_voice(c,lock,a.actor,a.transcript,a.destination,engine)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0
