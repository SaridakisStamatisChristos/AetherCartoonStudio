"""A1 / AC-12: strict ingress validation. Each case was a crash or a silent coercion at v0.1 (6175e18),
see docs/campaign-a/evidence/A1-repro-ac12.py. Inputs go through the real file loader."""
import copy
import json
import types
from pathlib import Path

import pytest

from aethercartoon import cli, schema, screenplay
from aethercartoon.config import AetherError, Settings

ROOT = Path(__file__).resolve().parent.parent
HELLO = json.loads((ROOT / "examples/films/hello.screenplay.json").read_text(encoding="utf-8"))
DAY = json.loads((ROOT / "examples/films/a-day-out.screenplay.json").read_text(encoding="utf-8"))


@pytest.fixture()
def settings():
    return Settings()


def write(tmp_path, data, name="x.screenplay.json", raw=None):
    p = tmp_path / name
    p.write_text(raw if raw is not None else json.dumps(data), encoding="utf-8")
    return p


def mutate(fn, base=HELLO):
    d = copy.deepcopy(base)
    fn(d)
    return d


def expect_error(tmp_path, settings, match, data=None, raw=None):
    p = write(tmp_path, data, raw=raw)
    with pytest.raises(AetherError, match=match) as info:
        screenplay.load(p, settings)
    return str(info.value)


@pytest.mark.parametrize("name", ["hello", "a-day-out"])
def test_baseline_examples_still_parse(settings, name):
    plan = screenplay.load(ROOT / f"examples/films/{name}.screenplay.json", settings)
    assert plan.id == name


CASES = [
    ("root is array", [], r"<root>: must be an object, got array"),
    ("root is null", None, r"<root>: must be an object, got null"),
    ("scenes null", mutate(lambda d: d.update(scenes=None)), r"scenes: must be an array, got null"),
    ("output null", mutate(lambda d: d.update(output=None)), r"output: must be an object, got null"),
    ("array as scalar", mutate(lambda d: d["output"].update(fps=[24])), r"output\.fps: must be an integer, got array"),
    ("bool as number", mutate(lambda d: d["output"].update(fps=True)), r"output\.fps: must be an integer, got boolean"),
    ("string as number", mutate(lambda d: d["output"].update(fps="24")), r"output\.fps: must be an integer, got string"),
    ("float width", mutate(lambda d: d["output"].update(width=1280.5)), r"output\.width: must be an integer"),
    ("zero canvas height", mutate(lambda d: d.update(canvas={"width": 1920, "height": 0})), r"canvas\.height: 0 outside"),
    ("odd width", mutate(lambda d: d["output"].update(width=1281, height=721)), r"must be even"),
    ("bad aspect", mutate(lambda d: d["output"].update(width=1080, height=1080)), r"aspect ratio"),
    ("fps out of range", mutate(lambda d: d["output"].update(fps=0)), r"output\.fps: 0 outside 1\.\.120"),
    ("negative poster", mutate(lambda d: d.update(poster=-1)), r"poster: -1 must be >= 0"),
    ("string poster", mutate(lambda d: d.update(poster="abc")), r"poster: must be a number, got string"),
    ("poster true", mutate(lambda d: d.update(poster=True)), r"poster: must be a number, got boolean"),
    ("string boolean", mutate(lambda d: d.update(subtitles="no")), r"subtitles: must be true or false, got string"),
    ("unsupported transition", mutate(lambda d: d.update(transition={"kind": "spin"})), r"transition\.kind: must be one of"),
    ("transition string", mutate(lambda d: d.update(transition="fade")), r"transition: must be an object, got string"),
    ("fade zero duration", mutate(lambda d: d.update(transition={"kind": "fade", "duration": 0})), r'needs a duration > 0; use "kind": "cut"'),
    ("transition too long", mutate(lambda d: d.update(transition={"kind": "fade", "duration": 9})), r"transition\.duration: 9 must be <= 3"),
    ("duplicate scene ids", mutate(lambda d: d["scenes"].append(copy.deepcopy(d["scenes"][0]))), r"scenes\[1\]\.id: duplicate scene id 'hello'"),
    ("traversal scene id", mutate(lambda d: d["scenes"][0].update(id="../evil")), r"scenes\[0\]\.id: '\.\./evil' must be"),
    ("traversal film id", mutate(lambda d: d.update(id="..\\evil")), r"id: .* must be lowercase"),
    ("normalizable film id", mutate(lambda d: d.update(id="Hello World")), r"id: 'Hello World' must be lowercase"),
    ("characters object", mutate(lambda d: d["scenes"][0].update(characters={"name": "mia"})), r"scenes\[0\]\.characters: must be an array, got object"),
    ("together object", mutate(lambda d: d["scenes"][0]["script"].append({"together": {"who": "mia", "say": "x"}})),
     r"scenes\[0\]\.script\[2\]\.together: must be an array, got object"),
    ("together empty", mutate(lambda d: d["scenes"][0]["script"].append({"together": []})), r"together: needs at least 1"),
    ("together nested", mutate(lambda d: d["scenes"][0]["script"].append({"together": [{"together": []}]})), r"cannot be nested"),
    ("together extra key", mutate(lambda d: d["scenes"][0]["script"].append({"together": [{"who": "mia"}], "shot": "wide"})), r"unknown key\(s\) \['shot'\]"),
    ("say number", mutate(lambda d: d["scenes"][0]["script"][0].update(say=42)), r"script\[0\]\.say: must be a string, got integer"),
    ("say blank", mutate(lambda d: d["scenes"][0]["script"][0].update(say="   ")), r"script\[0\]\.say: must not be empty"),
    ("say too long", mutate(lambda d: d["scenes"][0]["script"][0].update(say="a" * 2001)), r"at most 2000 characters"),
    ("turn without who", mutate(lambda d: d["scenes"][0]["script"].append({"say": "hi"})), r"missing required key\(s\) \['who'\]"),
    ("unknown turn key", mutate(lambda d: d["scenes"][0]["script"][0].update(sayy="hi")), r"unknown key\(s\) \['sayy'\]"),
    ("dur NaN-free negative", mutate(lambda d: d["scenes"][0]["script"][0].update(dur=-2)), r"dur: -2 must be > 0"),
    ("missing script", mutate(lambda d: d["scenes"][0].pop("script")), r"missing required key\(s\) \['script'\]"),
    ("null passthrough", mutate(lambda d: d["scenes"][0].update(background=None)), r"background: must not be null"),
    ("character x string", mutate(lambda d: d["scenes"][0]["characters"][0].update(x="700")), r"x: must be a number, got string"),
]


@pytest.mark.parametrize("name,data,match", CASES, ids=[c[0] for c in CASES])
def test_rejects(tmp_path, settings, name, data, match):
    msg = expect_error(tmp_path, settings, match, data=data)
    assert "Traceback" not in msg


@pytest.mark.parametrize("raw,match", [
    ('{"id": "a", "id": "b", "scenes": []}', r"duplicate JSON key 'id'"),
    ('{"output": {"fps": NaN}, "scenes": []}', r"non-finite number NaN"),
    ('{"transition": {"kind": "fade", "duration": Infinity}, "scenes": []}', r"non-finite number Infinity"),
    ('{"scenes": [', r"invalid JSON"),
    ("", r"invalid JSON"),
])
def test_rejects_raw_json(tmp_path, settings, raw, match):
    expect_error(tmp_path, settings, match, raw=raw)


def test_cut_ignores_duration_and_fade_needs_one(tmp_path, settings):
    cut = screenplay.load(write(tmp_path, mutate(lambda d: d.update(transition={"kind": "cut", "duration": 2}))), settings)
    assert cut.transition is None and cut.transition_duration == 0.0
    fade = screenplay.load(write(tmp_path, mutate(lambda d: d.update(transition={"kind": "fade", "duration": 0.5}), DAY)), settings)
    assert fade.transition == "fade" and fade.transition_duration == 0.5


def test_derived_id_from_filename(tmp_path, settings):
    d = mutate(lambda d: d.pop("id"))
    assert screenplay.load(write(tmp_path, d, name="My Film.screenplay.json"), settings).id == "my-film"


@pytest.mark.parametrize("entry,match", [
    ({"rig": "girl", "height": 600, "voice": "af heart"}, r"voice: 'af heart' is not a Kokoro voice id"),
    ({"rig": "girl", "height": 600, "voice": "af_heart", "speed": "1"}, r"speed: must be a number, got string"),
    ({"rig": "girl", "height": 600, "voice": "af_heart", "lang": "el"}, r"lang: must be one of"),
    ({"rig": "girl", "voice": "af_heart"}, r"needs a 'height'"),
    ({"rig": "girl", "height": 0}, r"height: 0 must be > 0"),
    ({"narrator": "yes", "voice": "bm_george"}, r"narrator: must be true or false"),
    ({"narrator": True}, r"a narrator needs a voice"),
    ({"height": 500}, r"needs a 'rig' or a 'species'"),
])
def test_library_validation(tmp_path, settings, entry, match):
    lib = tmp_path / "lib.json"
    lib.write_text(json.dumps({"characters": {"mia": entry}}), encoding="utf-8")
    with pytest.raises(AetherError, match=match):
        screenplay.load_library(settings, lib)


def test_library_bad_name(tmp_path, settings):
    lib = tmp_path / "lib.json"
    lib.write_text(json.dumps({"characters": {"dr-lee": {"rig": "vet", "height": 700, "voice": "af_bella"}}}), encoding="utf-8")
    with pytest.raises(AetherError, match="names are lowercase letters"):
        screenplay.load_library(settings, lib)


def test_unknown_voice_fails_before_any_work(settings):
    from aethercartoon.pipeline import Producer

    plan = screenplay.parse(copy.deepcopy(HELLO), settings)
    plan.scenes[0].lines[0].voice = "zz_nobody"
    prod = Producer.__new__(Producer)
    prod.speech = types.SimpleNamespace(voices=lambda: ["af_heart", "am_michael"])
    with pytest.raises(AetherError, match=r"unknown Kokoro voice\(s\).*zz_nobody"):
        prod.preflight(plan)


def test_batch_isolates_bad_items(tmp_path, monkeypatch, capsys):
    good = write(tmp_path, HELLO, name="a.screenplay.json")
    write(tmp_path, None, name="b.screenplay.json", raw='{"scenes": [')                       # invalid JSON
    write(tmp_path, mutate(lambda d: d.update(subtitles="no")), name="c.screenplay.json")      # type error
    write(tmp_path, HELLO, name="d.screenplay.json")                                           # duplicate film id
    produced = []

    def fake_produce(ns):
        produced.append(Path(ns.screenplay).name)
        if Path(ns.screenplay).name == "e.screenplay.json":
            raise RuntimeError("boom")
        return 0

    write(tmp_path, mutate(lambda d: d.update(id="other")), name="e.screenplay.json")           # unexpected crash
    monkeypatch.setattr(cli, "cmd_produce", fake_produce)
    code = cli.main(["batch", str(tmp_path)])
    out = capsys.readouterr()
    assert code == 1
    assert produced == ["a.screenplay.json", "e.screenplay.json"]
    assert "invalid JSON" in out.err and "subtitles: must be true or false" in out.err
    assert "also produced by" in out.err and "unexpected RuntimeError: boom" in out.err
    assert out.out.count("FAIL") == 4 and out.out.count("OK  ") == 1
    assert good.exists()


def test_cli_user_error_has_no_traceback(tmp_path, capsys):
    p = write(tmp_path, [], name="bad.screenplay.json")
    assert cli.main(["produce", str(p), "--dry-run"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "Traceback" not in err and "must be an object" in err


def test_schema_helpers_reject_bool_and_nonfinite():
    for bad in (True, float("nan"), float("inf"), "1"):
        with pytest.raises(schema.SchemaError):
            schema.number(bad, "x")
    assert schema.integer(3, "x") == 3
    with pytest.raises(schema.SchemaError):
        schema.integer(3.0, "x")


@pytest.mark.parametrize("mod,match", [
    (lambda d: d["scenes"][0].update(music="song.mp3"), r"scenes\[0\]\.music: music is not supported"),
    (lambda d: d["scenes"][0].update(musicVolume=0.2), r"scenes\[0\]\.musicVolume: music is not supported"),
    # A8: scene "sounds" are supported now (tests/test_sfx.py); per-turn audio files stay rejected
    (lambda d: d["scenes"][0]["script"][0].update(audio="line.wav"), r"script\[0\]\.audio: explicit audio files are not supported"),
])
def test_audio_assets_rejected_until_verifiable(tmp_path, settings, mod, match):
    expect_error(tmp_path, settings, match, data=mutate(mod))
