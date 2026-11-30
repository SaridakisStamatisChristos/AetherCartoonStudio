"""A6: composition audit for network references (CSS url()/@import, srcset, poster, JS fetch/XHR/WebSocket/imports),
run on every composition the renderer is about to load, including one reused from cache."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from aethercartoon import pipeline
from aethercartoon.config import AetherError, Settings
from aethercartoon.offline_audit import audit_composition, audit_text
from aethercartoon.pipeline import Producer

POSITIVE = {
    "img.html": '<img src="https://e.com/x.png">',
    "proto-relative.html": "<link href='//cdn.e.com/a.css' rel=stylesheet>",
    "srcset.html": '<img srcset="local.png 1x, https://e.com/x2.png 2x">',
    "poster.html": "<video poster=http://e.com/p.jpg>",
    "font-import.html": '<style>@import url("https://fonts.googleapis.com/css2?family=Inter");</style>',
    "inline-style.html": '<div style="background:url(https://e.com/b.png)"></div>',
    "inline-fetch.html": "<script>fetch('https://e.com/x')</script>",
    "url.css": "body{background:url( 'http://e.com/a.png' )}",
    "import.css": '@import "https://e.com/x.css";',
    "ws.js": 'const x = new WebSocket("wss://e.com/s")',
    "xhr.js": 'xhr.open("GET", "https://e.com/a")',
    "dyn-import.js": 'import("https://esm.sh/x")',
    "static-import.js": 'import {a} from "https://esm.sh/x"',
    "prop.js": 'img.src = "https://e.com/a.png"',
    "refresh.html": '<meta http-equiv="refresh" content="0; url=https://e.com">',
    "svg-image.svg": '<image xlink:href="https://e.com/a.png"/>',
    "beacon.js": "navigator.sendBeacon('https://e.com/b', d)",
}
# Taken from the real rig bundle / GSAP / compiler output: URL strings that are never fetched.
NEGATIVE = {
    "ns.js": "document.createElementNS('http://www.w3.org/2000/svg','g')",
    "licence.js": "/* https://gsap.com/standard-license */",
    "rig-action.js": "fetch(distance = 260, { delay = 0.7 } = {}) {",
    "svg-ref.js": "el.setAttribute('fill', `url(#${id}-grad)`)",
    "local.html": '<img src="voice/a.png"><a href="#x">',
    "data-uri.html": '<img src="data:image/png;base64,AAAA">',
    "local.css": "a{background:url(img/a.png)}",
    "comment.js": "// see https://example.com/docs",
    "xmlns.html": '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
}


@pytest.mark.parametrize("name", sorted(POSITIVE))
def test_network_fetch_contexts_are_found(name):
    assert audit_text(POSITIVE[name], name), name


@pytest.mark.parametrize("name", sorted(NEGATIVE))
def test_non_fetched_urls_are_not_flagged(name):
    assert audit_text(NEGATIVE[name], name) == []


def test_findings_name_file_and_line(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "index.html").write_text("<html>\n<body>\n<img src='https://e.com/a.png'>\n")
    (tmp_path / "sub" / "x.css").write_text("a{}\n@import 'https://e.com/b.css';\n")
    (tmp_path / "voice.wav").write_bytes(b"https://not-text")
    found = audit_composition(tmp_path)
    assert [f.split(": ")[0] for f in found] == ["index.html:3", "sub/x.css:2"]


def _render_stub(tmp_path, offline):
    comp = tmp_path / "comp"
    comp.mkdir()
    (comp / "index.html").write_text("<style>@import url('https://fonts.googleapis.com/css2?family=X');</style>")
    renderer_calls = []
    me = SimpleNamespace(s=Settings(offline=offline), prov=SimpleNamespace(problems=[], render_inputs=lambda: {}),
                         renders=SimpleNamespace(dir=tmp_path / "renders", path=lambda k: tmp_path / "renders" / f"{k}.mp4"),
                         _cached=lambda store, key: False, _lock=lambda *a: nullcontext(), env={})
    me._audit_composition = lambda c: Producer._audit_composition(me, c)
    plan = SimpleNamespace(fps=24, quality="draft", canvas=(1280, 720))
    return me, comp, plan, renderer_calls


def test_offline_render_refuses_a_composition_reused_from_cache(tmp_path, monkeypatch):
    """The render stage audits what it is about to load, whether or not the compile stage just built it."""
    me, comp, plan, calls = _render_stub(tmp_path, offline=True)
    monkeypatch.setattr(pipeline, "run", lambda *a, **k: calls.append(a))
    with pytest.raises(AetherError, match="offline mode: .*network resources.*fonts.googleapis.com"):
        Producer._render(me, comp, "k" * 64, plan, False, tmp_path)
    assert calls == [], "the renderer must not be started"


def test_online_render_records_the_reference_as_not_release_qualified(tmp_path, monkeypatch):
    me, comp, plan, calls = _render_stub(tmp_path, offline=False)

    class Stop(Exception):
        pass

    def fake_run(*a, **k):
        raise Stop

    monkeypatch.setattr(pipeline, "run", fake_run)
    monkeypatch.setattr(pipeline.renderer, "command", lambda s: ["node", "hf"])
    monkeypatch.setattr(pipeline.renderer, "render_env", lambda s, env, d: {})
    with pytest.raises(Stop):
        Producer._render(me, comp, "k" * 64, plan, False, tmp_path)
    assert me.prov.problems and "network resources" in me.prov.problems[0]
