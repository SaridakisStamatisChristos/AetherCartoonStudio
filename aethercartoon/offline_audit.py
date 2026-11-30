"""Static audit of a compiled composition for network resource references (A6).

v0.1 looked only at src=/href= attributes in index.html, and only when a composition was freshly compiled in offline
mode: a composition reused from cache was never audited, and CSS url()/@import, srcset, poster, JS fetch/XHR/WebSocket
or module imports in the bundled scripts were not looked at.

Scope and honesty: this reads the files the renderer will load (HTML incl. inline <style>/<script>, CSS, JS, SVG) and
flags *fetch contexts* whose target is a network URL (http/https/ws/wss/ftp or scheme-relative //host). It does not
flag URL strings that are never fetched (XML namespace URIs, licence comments). It is not a JavaScript sandbox: code that
builds a URL at run time is not detected here. Enforcement is the OS network boundary of the offline qualification
(docs/OFFLINE.md); this audit is the early, explainable failure in front of it.
"""
from __future__ import annotations

import re
from pathlib import Path

NET = r"(?:(?:https?|wss?|ftp):)?//(?![/\s])"           # scheme-relative //host counts; /// and // comments do not
_Q = r"""["'`]"""

# HTML attributes whose value the browser fetches (srcset may list several candidates).
HTML_ATTR = re.compile(r"""\b(src|href|srcset|imagesrcset|poster|data|action|formaction|xlink:href|background|ping|manifest|lowsrc)\s*=\s*(["']?)([^"'>\s]*(?:\s[^"'>]*)?)\2""", re.I)
META_REFRESH = re.compile(r"""http-equiv\s*=\s*["']?refresh["']?[^>]*content\s*=\s*["'][^"']*url\s*=\s*""" + NET, re.I)
CSS = [re.compile(r"url\(\s*[\"']?\s*" + NET, re.I), re.compile(r"@import\s+(?:url\(\s*)?[\"']?\s*" + NET, re.I)]
JS = [
    re.compile(r"\b(?:fetch|importScripts|EventSource|WebSocket|sendBeacon|Worker|SharedWorker)\s*\(\s*" + _Q + NET),
    re.compile(r"\.open\(\s*" + _Q + r"[A-Za-z]+" + _Q + r"\s*,\s*" + _Q + NET),                # XMLHttpRequest
    re.compile(r"\bimport\s*\(\s*" + _Q + NET),                                                   # dynamic import
    re.compile(r"\bimport\s+(?:[\w*{}\s,]+\s+from\s+)?" + _Q + NET),                              # static import
    re.compile(r"\.(?:src|href|srcset|poster)\s*=\s*" + _Q + NET),                               # el.src = "https://…"
]
TEXT_SUFFIXES = {".html", ".htm", ".svg", ".css", ".js", ".mjs", ".xhtml"}
_NET_START = re.compile(r"^\s*" + NET, re.I)


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _snip(text: str, m: re.Match) -> str:
    """The matched context plus its target URL (up to the closing quote/paren/space)."""
    tail = re.match(r"""[^\s"'`)>]{0,80}""", text[m.end():]).group(0)
    return (m.group(0) + tail).strip()[:120]


def _scan_css(text: str, rel: str, out: list, base: int = 0, full: str | None = None) -> None:
    for rx in CSS:
        for m in rx.finditer(text):
            out.append(f"{rel}:{_line(full or text, base + m.start())}: {_snip(text, m)}")


def _scan_js(text: str, rel: str, out: list, base: int = 0, full: str | None = None) -> None:
    for rx in JS:
        for m in rx.finditer(text):
            out.append(f"{rel}:{_line(full or text, base + m.start())}: {_snip(text, m)}")


def audit_text(text: str, rel: str) -> list[str]:
    out: list[str] = []
    suffix = Path(rel).suffix.lower()
    if suffix in (".css",):
        _scan_css(text, rel, out)
    elif suffix in (".js", ".mjs"):
        _scan_js(text, rel, out)
        _scan_css(text, rel, out)           # injected stylesheets: el.style.background = "url(https://…)"
    else:                                   # HTML / SVG: attributes + inline style + inline script
        for m in HTML_ATTR.finditer(text):
            value = m.group(3)
            candidates = [c.strip().split(" ")[0] for c in value.split(",")] if m.group(1).lower().endswith("srcset") else [value]
            if any(_NET_START.match(c) for c in candidates):
                out.append(f"{rel}:{_line(text, m.start())}: {m.group(0)[:80]}")
        for m in META_REFRESH.finditer(text):
            out.append(f"{rel}:{_line(text, m.start())}: meta refresh to a network URL")
        for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", text, re.S | re.I):
            _scan_css(m.group(1), rel, out, m.start(1), text)
        for m in re.finditer(r"\bstyle\s*=\s*([\"'])(.*?)\1", text, re.S | re.I):
            _scan_css(m.group(2), rel, out, m.start(2), text)
        for m in re.finditer(r"<script\b[^>]*>(.*?)</script>", text, re.S | re.I):
            _scan_js(m.group(1), rel, out, m.start(1), text)
            _scan_css(m.group(1), rel, out, m.start(1), text)
    return sorted(set(out))


def audit_composition(comp: Path) -> list[str]:
    """Every network fetch context in the files under comp, as 'relpath:line: snippet' (empty = clean)."""
    findings: list[str] = []
    for f in sorted(comp.rglob("*")):
        if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES:
            findings += audit_text(f.read_text(encoding="utf-8", errors="replace"), f.relative_to(comp).as_posix())
    return findings
