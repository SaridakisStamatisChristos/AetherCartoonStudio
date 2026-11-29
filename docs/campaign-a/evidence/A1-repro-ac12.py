import json, copy, math, sys
sys.path.insert(0, '.')
from aethercartoon import screenplay
from aethercartoon.config import Settings, AetherError
s = Settings()
base = json.load(open('examples/films/hello.screenplay.json', encoding='utf-8'))
cases = {
 "root is list": [],
 "output.fps bool": {"output": {"fps": True}},
 "output.fps string": {"output": {"fps": "24"}},
 "output.width float": {"output": {"width": 1280.7, "height": 720}},
 "fps NaN": {"output": {"fps": float('nan')}},
 "transition dur inf": {"transition": {"kind": "fade", "duration": float('inf')}},
 "canvas height 0": {"canvas": {"width": 1920, "height": 0}},
 "poster negative": {"poster": -5},
 "poster string": {"poster": "abc"},
 "subtitles string": {"subtitles": "no"},
 "scenes null": {"scenes": None},
 "characters is dict": "CHARS_DICT",
 "together not list": "TOGETHER",
 "say is number": "SAY_NUM",
 "id normalized collision": {"id": "Hello World!!"},
 "scene id traversal": "SCENE_TRAV",
 "transition not object": {"transition": "fade"},
 "fade zero": {"transition": {"kind": "fade", "duration": 0}},
}
for name, mod in cases.items():
    d = copy.deepcopy(base)
    if mod == []: d = []
    elif mod == "CHARS_DICT": d["scenes"][0]["characters"] = {"name": "mia"}
    elif mod == "TOGETHER": d["scenes"][0]["script"].append({"together": {"who": "mia", "say": "x"}})
    elif mod == "SAY_NUM": d["scenes"][0]["script"][0]["say"] = 42
    elif mod == "SCENE_TRAV": d["scenes"][0]["id"] = "../x"
    else: d.update(mod)
    try:
        p = screenplay.parse(d, s)
        print(f"ACCEPTED  {name}: id={p.id} fps={p.fps!r} w={p.width!r} poster={p.poster!r} subs={p.subtitles!r} t={p.transition}/{p.transition_duration}")
    except AetherError as e:
        print(f"rejected  {name}: {str(e)[:70]}")
    except Exception as e:
        print(f"CRASH     {name}: {type(e).__name__}: {str(e)[:70]}")
