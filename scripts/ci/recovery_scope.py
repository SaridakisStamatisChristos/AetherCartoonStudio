"""Bound the owner-requested Studio #14 recovery; other changes run full CI."""
import copy
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
BASE = "2e795a8d596b3da8ff77fa1d47f8f5979183caeb"
CHARACTER = "47a402ba45d2af7a6d1b26669025c79fb0835eb2"
ALLOWED = {
    "install.ps1", "tests/test_installer.py", ".github/workflows/ci.yml",
    "scripts/ci/recovery_scope.py", "tests/test_ci_recovery_scope.py", "aether.lock.json",
    "README.md", "THIRD_PARTY_NOTICES.md", "docs/ACE-CONTRACT.md", "docs/ARCHITECTURE.md",
    "docs/LICENSES.md", "docs/sbom/aethercartoonstudio.cdx.json", "docs/campaign-b/STATE.md",
    "docs/campaign-b/B12-SCOPED-CI.md",
}


def accepts(paths, before, after):
    if not paths or not set(paths) <= ALLOWED:
        return False
    previous = copy.deepcopy(before)
    try:
        candidate = after["dependencies"]["character-skill-build"]["commit"]
        original = before["dependencies"]["character-skill-build"]["commit"]
        if candidate not in (original, CHARACTER):
            return False
        previous["dependencies"]["character-skill-build"]["commit"] = candidate
    except (KeyError, TypeError):
        return False
    return previous == after


def main():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()
    head = os.environ.get("HEAD_SHA") or git("rev-parse", "HEAD")
    branch = os.environ.get("HEAD_REF") or git("branch", "--show-current")
    scoped, paths = False, []
    if branch == "campaign-b/ace-adoption" and subprocess.run(
        ["git", "merge-base", "--is-ancestor", BASE, head], cwd=ROOT, capture_output=True).returncode == 0:
        paths = git("diff", "--name-only", BASE, head).splitlines()
        before = json.loads(git("show", BASE + ":aether.lock.json"))
        after = json.loads(git("show", head + ":aether.lock.json"))
        scoped = accepts(paths, before, after)
    print(json.dumps({"recovery":scoped, "head":git("rev-parse",head), "base":BASE, "changedPaths":paths,
        "mode":"units-and-offline-both-platforms" if scoped else "full-ci",
        "priorRun":"https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47129452444",
        "notRerun":["cold/warm render jobs; passed on both platforms at base"] if scoped else [],
        "finalCampaignVerdict":"UNVERIFIED"}))


if __name__ == "__main__":
    main()
