"""A9 targeted mutation run: does the test suite detect each operator of tests/a9_mutants.py?

usage: python A9-mutation.py <scratch> [operator ...] [-- extra pytest args]   (default: every operator, unit suite)

For the null control ("none") and every operator: write <scratch>/<op>/site/sitecustomize.py that applies the operator
in EVERY Python process started with that PYTHONPATH (pytest and the CLI / worker subprocesses it starts) and drops a
marker file per process; run `python -m pytest -q -p no:cacheprovider tests` (plus extra args) with a JUnit report.
Classification:
  detected    pytest exit 1 with >= 1 failing test (the failing test ids are listed)
  survived    pytest exit 0: no test noticed the change
  invalid     the operator was not applied (no marker from the pytest process) or pytest could not run (exit >= 2)
  timeout     no result within the limit (unresolved)
The null control must pass with the same machinery. Writes only under <scratch>; the source tree is not edited.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))
import a9_mutants  # noqa: E402

SITE = '''import os, sys
_name = os.environ.get("AETHER_MUTANT")
if _name:
    sys.path[:0] = [{root!r}, {tests!r}]
    if _name != "none":
        import a9_mutants
        a9_mutants.apply(_name)
    _m = os.environ.get("AETHER_MUTANT_MARKS")
    if _m:
        os.makedirs(_m, exist_ok=True)
        open(os.path.join(_m, "%d.txt" % os.getpid()), "w").write(_name + "\\n" + " ".join(sys.argv)[:300])
'''


def failing(junit: Path) -> list[str]:
    if not junit.is_file():
        return []
    out = []
    for tc in ET.parse(junit).getroot().iter("testcase"):
        if tc.find("failure") is not None or tc.find("error") is not None:
            out.append(f"{tc.get('classname', '').split('.')[-1]}::{tc.get('name')}")
    return out


def counts(junit: Path) -> dict:
    if not junit.is_file():
        return {}
    r = ET.parse(junit).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    return {k: int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")}


def run(scratch: Path, op: str, extra: list[str], timeout: int) -> dict:
    d = scratch / op
    site, marks = d / "site", d / "marks"
    site.mkdir(parents=True, exist_ok=True)
    (site / "sitecustomize.py").write_text(SITE.format(root=str(ROOT), tests=str(ROOT / "tests")), encoding="utf-8")
    env = dict(os.environ, AETHER_MUTANT=op, AETHER_MUTANT_MARKS=str(marks),
               PYTHONPATH=str(site) + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""))
    junit = d / "junit.xml"
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml", str(junit), "tests", *extra]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        code, tail = p.returncode, (p.stdout + p.stderr)[-1500:]
    except subprocess.TimeoutExpired:
        code, tail = None, "timeout"
    (d / "pytest.log").write_text(tail, encoding="utf-8")
    applied = sorted({m.read_text(encoding="utf-8").splitlines()[0] for m in marks.glob("*.txt")}) if marks.is_dir() else []
    procs = len(list(marks.glob("*.txt"))) if marks.is_dir() else 0
    fails = failing(junit)
    if code is None:
        verdict = "timeout"
    elif applied != [op]:
        verdict = "invalid"
    elif code == 1 and fails:
        verdict = "detected"
    elif code == 0:
        verdict = "survived"
    else:
        verdict = "invalid"
    return {"operator": op, "family": a9_mutants.OPERATORS[op][0] if op in a9_mutants.OPERATORS else "control",
            "description": (a9_mutants.OPERATORS[op][1].__doc__ or "").strip() if op in a9_mutants.OPERATORS else "no mutation",
            "verdict": verdict, "exit": code, "seconds": round(time.time() - t0, 1), "python_processes_marked": procs,
            "counts": counts(junit), "failing_tests": fails[:40], "failing_total": len(fails)}


def main() -> int:
    args = sys.argv[1:]
    extra = args[args.index("--") + 1:] if "--" in args else []
    args = args[:args.index("--")] if "--" in args else args
    scratch, ops = Path(args[0]), args[1:] or list(a9_mutants.OPERATORS)
    scratch.mkdir(parents=True, exist_ok=True)
    results = []
    for op in ["none", *ops]:
        r = run(scratch, op, extra, timeout=1200)
        results.append(r)
        print(f"{op:28s} {r['verdict']:9s} exit={r['exit']} {r['seconds']:6.1f}s failing={r['failing_total']} {r['counts']}", flush=True)
        (scratch / "summary.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    null_ok = results[0]["verdict"] == "survived"
    print("null control passes:", null_ok)
    print({v: sum(r["verdict"] == v for r in results[1:]) for v in ("detected", "survived", "invalid", "timeout")})
    return 0 if null_ok else 1


if __name__ == "__main__":
    sys.exit(main())
