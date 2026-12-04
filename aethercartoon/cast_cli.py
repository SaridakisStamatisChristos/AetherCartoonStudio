"""C5 explicit local catalog operations. No creative calls or rendering."""
from pathlib import Path
import json
from .config import AetherError,Settings
from .project_schema import decode,canonical,MAX_BYTES,sha
from .project_store import read_limited,write_new
from .cast_catalog import load_catalog,lock_cast,validate_locked


def register(parser):
    sub=parser.add_subparsers(dest="cast_command",required=True)
    for name in ("catalog","select","lock","validate"):
        p=sub.add_parser(name)
        p.add_argument("--ace-root",type=Path)
        if name=="catalog":
            p.add_argument("destination",type=Path)
        elif name=="select":
            p.add_argument("species")
            p.add_argument("--actions",nargs="*",default=[])
            p.add_argument("--speech",action="store_true")
            p.add_argument("--identity")
            p.add_argument("--prefer",nargs="*",default=[])
        elif name=="lock":
            p.add_argument("choices",type=Path)
            p.add_argument("destination",type=Path)
        else:
            p.add_argument("lock",type=Path)
        p.set_defaults(fn=execute)


def execute(a):
    s=Settings(offline=True,**({"char_root":a.ace_root} if a.ace_root else {}))
    c=load_catalog(s)
    if a.cast_command=="catalog":
        raw=canonical(c.raw,8*1024*1024)
        write_new(a.destination,raw)
        result={"ace_commit":c.commit,"sha256":c.sha256,"characters":len(c.characters)}
    elif a.cast_command=="select":
        result=c.select(species=a.species,actions=a.actions,speech=a.speech,identity=a.identity,preferences=a.prefer)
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
            validate_locked(c,decode(read_limited(a.lock,MAX_BYTES)),voices,identity)
            result={"valid":True}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0
