"""Mouth oracle before/after (REST_REFERENCES off/on) on kept generations: every line's status, r, contrast."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from aethercartoon import avvisual, verify as V  # noqa: E402

rows = {}
for g in sys.argv[1:]:
    for flag in (False, True):
        avvisual.REST_REFERENCES = flag
        rep = V.verify_film(Path(g), sheet=False, write=False)
        for ln in rep["checks"]["mouth"]["lines"]:
            key = (Path(g).parts[-4] if "generations" in g or "failed" in g else g, ln["scene"], ln["who"], ln["text"])
            rows.setdefault(key, {})[flag] = (ln["status"], ln.get("r"), ln.get("contrast"))
        print(g, "rest" if flag else "old", rep["checks"]["mouth"]["status"], "film", rep["status"], flush=True)
changed = flipped = 0
for k, v in rows.items():
    a, b = v.get(False), v.get(True)
    if a != b:
        changed += 1
        flipped += a[0] != b[0]
        print(" ", k[1], k[2], k[3][:40], "|", a, "->", b)
print(f"lines {len(rows)}, changed numbers {changed}, changed status {flipped}")
