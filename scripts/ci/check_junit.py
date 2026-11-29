"""Summarise JUnit XML and enforce skip policy (INV-08: no gate passes by omission).

    python scripts/ci/check_junit.py report.xml [--no-skips] [--allow-skip PATTERN ...] [--min-tests N]
Exit 1 on failures/errors, on any skip not matching an allowed pattern, or fewer tests than --min-tests.
"""
import argparse
import re
import sys
import xml.etree.ElementTree as ET

ap = argparse.ArgumentParser()
ap.add_argument("xml")
ap.add_argument("--no-skips", action="store_true")
ap.add_argument("--allow-skip", action="append", default=[])
ap.add_argument("--min-tests", type=int, default=1)
a = ap.parse_args()
cases = list(ET.parse(a.xml).getroot().iter("testcase"))
failed = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
skipped = [c for c in cases if c.find("skipped") is not None]
print(f"tests={len(cases)} passed={len(cases) - len(failed) - len(skipped)} failed={len(failed)} skipped={len(skipped)}")
bad = []
for c in skipped:
    name = f"{c.get('classname')}::{c.get('name')}"
    reason = (c.find("skipped").get("message") or "").strip()
    allowed = not a.no_skips and any(re.search(p, name) for p in a.allow_skip)
    print(f"  skip {'(allowed)' if allowed else '(NOT ALLOWED)'} {name}: {reason}")
    if not allowed:
        bad.append(name)
for c in failed:
    print(f"  FAIL {c.get('classname')}::{c.get('name')}")
if failed or bad or len(cases) < a.min_tests:
    sys.exit(1)
