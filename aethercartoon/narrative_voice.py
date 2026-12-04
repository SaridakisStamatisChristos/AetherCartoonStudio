"""C3 real local A-engine voice observations. No creative API or renderer."""
from __future__ import annotations
from pathlib import Path
import tempfile
from dataclasses import replace
from .config import AetherError, Settings, ROOT
from .project_schema import canonical,sha
from .narrative_review import wav_measurement
from .project_store import write_new, read_limited

# Fixed independent calibration phrases, not generated model outputs.
SAMPLES=(
    "The small boat drifted slowly across the quiet lake.",
    "Listen carefully. Can you hear the rain on the window?",
    "We have three choices, and each choice changes our story.",
)
VOICES=(("af_heart","en-us",1.0),("am_puck","en-us",1.0),("bm_george","en-gb",1.0))


def calibrate(settings=None):
    """Cold local synthesis for pinned voices, with sample-level evidence."""
    from .tts import SpeechEngine
    settings=settings or Settings(offline=True)
    with tempfile.TemporaryDirectory(prefix="c3-voice-") as work:
        s=replace(settings,cache_dir=Path(work)/"cache",offline=True)
        engine=SpeechEngine(s,force=True)
        identity=engine.identity()
        if (identity["model_sha256"]!=s.lock["kokoro"]["model"]["sha256"] or
            identity["voices_sha256"]!=s.lock["kokoro"]["voices"]["sha256"] or
            identity["kokoro-onnx"]!=s.lock["kokoro"]["package"].split("==")[1]):
            raise AetherError("unpinned Kokoro runtime or weights")
        known=set(engine.voices())
        profiles=[]
        evidence=[]
        for voice,language,speed in VOICES:
            if voice not in known:
                raise AetherError("approved calibration voice missing")
            rows=[]
            for sample in SAMPLES:
                clip=engine.speak(sample,voice,speed=speed,lang=language)
                if clip.cached or clip.meta.get("provider")!="CPUExecutionProvider":
                    raise AetherError("calibration must use fresh CPU synthesis")
                raw=read_limited(clip.path,64*1024*1024)
                result=wav_measurement(voice,language,sample,raw)
                p=result["profile"]
                if abs(p["seconds"]-clip.duration)>1/clip.sample_rate:
                    raise AetherError("independent WAV duration mismatch")
                rows.append({"speech_key":clip.key,"transcript":sample,"sample":result["evidence"],
                             "words":p["words"],"seconds":p["seconds"],"peak_dbfs":clip.meta["peak_dbfs"]})
            receipt={"voice":voice,"language":language,"speed":speed,"runtime":identity,"samples":rows,
                     "provenance":"fresh pinned A SpeechEngine CPU synthesis"}
            profiles.append({"id":voice,"language":language,"words":sum(x["words"] for x in rows),
                             "seconds":sum(x["seconds"] for x in rows),"evidence_sha256":sha(canonical(receipt))})
            evidence.append(receipt)
        if engine.stats["synthesized"]!=len(VOICES)*len(SAMPLES) or engine.stats["reused"]:
            raise AetherError("calibration synthesis count mismatch")
        return {"schema_version":1,"profiles":profiles,"evidence":evidence,"synthesized":engine.stats["synthesized"],
                "rendered_films":0,"basis":"calibration observations, not guaranteed final speech duration"}


def install_network_guard():
    """Process-local Python audit guard; retain real socket/SSL classes.

    Unix-domain sockets remain available for local event-loop plumbing.
    Native extensions are not covered by this guard; the Linux CI job also
    runs under the existing A6 OS network namespace.
    """
    import socket
    import sys
    def deny(event,args):
        if event=="socket.__new__" and args[1] in (socket.AF_INET,socket.AF_INET6):
            raise PermissionError("Internet sockets denied during voice calibration")
        if event in ("socket.getaddrinfo","socket.gethostbyname","socket.gethostbyaddr","socket.getnameinfo"):
            raise PermissionError("DNS denied during voice calibration")
    sys.addaudithook(deny)


def main():
    import argparse
    import os
    ap=argparse.ArgumentParser(description="Measure pinned A Kokoro voices locally; no video")
    ap.add_argument("destination",type=Path)
    a=ap.parse_args()
    if a.destination.exists() or a.destination.is_symlink():
        raise AetherError("measurement destination exists")
    os.environ["ONNX_PROVIDER"]="CPUExecutionProvider"
    # Dedicated CLI process: irreversible audit hook is scoped to this process.
    install_network_guard()
    result=calibrate()
    write_new(a.destination,canonical(result))
    print("C3 voice calibration:",len(result["profiles"]),"voices,",result["synthesized"],"fresh clips; zero films")


if __name__=="__main__":
    main()
