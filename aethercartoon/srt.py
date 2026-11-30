"""SubRip writing and strict comparison against the expected schedule (A4 / AC-13, NEW-A4-01).

Writing: entries are ordered by start time (stable for equal starts: screenplay order), so simultaneous speech
does not produce out-of-order cues; text lines are kept, blank lines inside a text are dropped (a blank line ends
a SubRip block).

Comparison: count, numbering 1..n, order, full text (line breaks significant), start AND end of every entry
within STAMP_TOL (millisecond rounding of the format), start < end, inside the film. SRT carries no speaker, so
actor association is checked on the compiled schedule (expect.py), not here.
"""
from __future__ import annotations

import re
from pathlib import Path

STAMP_TOL = 0.0015
_STAMP = r"(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})"
_TIMING = re.compile(rf"^{_STAMP} --> {_STAMP}$")


def stamp(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def clean_text(text: str) -> str:
    return "\n".join(line.strip() for line in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip())


def ordered(entries: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    return [e for _, e in sorted(enumerate(entries), key=lambda p: (round(p[1][0], 6), p[0]))]


def write(path: Path, entries: list[tuple[float, float, str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for n, (b, e, text) in enumerate(ordered(entries), 1):
            fh.write(f"{n}\n{stamp(b)} --> {stamp(e)}\n{clean_text(text)}\n\n")


def parse(text: str) -> tuple[list[dict], list[str]]:
    """Strict parse. Returns (entries, problems); never raises on malformed input."""
    entries, problems = [], []
    body = text.lstrip("﻿").replace("\r\n", "\n")
    if not body.strip():
        return [], []
    for k, block in enumerate(re.split(r"\n[ \t]*\n", body.strip("\n"))):
        rows = block.split("\n")
        if len(rows) < 3:
            problems.append(f"block {k + 1}: needs an index, a timing line and text")
            continue
        if not rows[0].strip().isdigit():
            problems.append(f"block {k + 1}: index {rows[0]!r} is not a number")
            continue
        m = _TIMING.match(rows[1].strip())
        if not m:
            problems.append(f"block {k + 1}: bad timing line {rows[1]!r}")
            continue
        g = list(map(int, m.groups()))
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        entries.append({"index": int(rows[0]), "start": start, "end": end, "text": "\n".join(r.strip() for r in rows[2:])})
    return entries, problems


def compare(path: Path, expected: list[tuple[float, float, str]], film_duration: float) -> dict:
    exp = [(b, e, clean_text(t)) for b, e, t in ordered(expected)]
    try:
        got, problems = parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        return {"status": "FAIL", "problems": [f"unreadable: {exc}"]}
    if len(got) != len(exp):
        problems.append(f"{len(got)} entries, expected {len(exp)}")
    for n, g in enumerate(got, 1):
        if g["index"] != n:
            problems.append(f"entry {n}: numbered {g['index']}")
        if not g["start"] < g["end"]:
            problems.append(f"entry {n}: start {g['start']:.3f} >= end {g['end']:.3f}")
        if g["end"] > film_duration + STAMP_TOL:
            problems.append(f"entry {n}: ends at {g['end']:.3f} s, after the {film_duration:.3f} s film")
    for a, b in zip(got, got[1:]):
        if b["start"] < a["start"]:
            problems.append(f"entry {b['index']}: starts before entry {a['index']}")
    worst = 0.0
    for n, (g, (b, e, t)) in enumerate(zip(got, exp), 1):
        if g["text"] != t:
            problems.append(f"entry {n}: text {g['text']!r} != {t!r}")
        for what, have, want in (("start", g["start"], b), ("end", g["end"], e)):
            worst = max(worst, abs(have - want))
            if abs(have - want) > STAMP_TOL:
                problems.append(f"entry {n}: {what} {have:.3f} s, expected {want:.3f} s")
    return {"status": "FAIL" if problems else "PASS", "entries": len(got), "expected": len(exp), "max_time_error_s": round(worst, 4),
            "tolerance_s": STAMP_TOL, "problems": problems[:20]}
