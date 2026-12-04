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


C0_BASE = "95a5dffe157edd4888dd2105f3fd1df8b06e5452"
C0_BRANCH = "campaign-c/c0-integration-baseline"
C0_ALLOWED = {
    "AGENTS.md", "CLAUDE.md", "docs/campaign-c/STATE.md",
    "scripts/campaign_c/c0_pair.py", "tests/test_campaign_c0_pair.py",
    ".github/workflows/campaign-c0.yml", ".github/workflows/ci.yml",
    "scripts/ci/recovery_scope.py", "tests/test_ci_recovery_scope.py",
}


C1_BASE = "6c3d3fe5ef87d5d5d9918851e68b006b1edf9afc"
C1_ALLOWED = {
    "aethercartoon/project_assets.py", "aethercartoon/asset_cli.py", "tests/test_project_assets.py",
    "aethercartoon/cast_scenes.py", "aethercartoon/cast_project.py", "scripts/campaign_c/c5_qualify.py",
    "docs/CAMPAIGN-C.md", "docs/campaign-c/START-HERE.md", "docs/campaign-c/C5-EVIDENCE.md",
    "pyproject.toml",
    "aethercartoon/creative_provider.py", "aethercartoon/provider_http.py", "tests/test_creative_provider.py",
    "aethercartoon/provider_worker.py", "aethercartoon/provider_config.py",
    "aethercartoon/narrative_planner.py", "aethercartoon/narrative_cli.py",
    "aethercartoon/narrative_review.py", "tests/test_narrative_review.py",
    "aethercartoon/narrative_voice.py", "tests/test_narrative_qualification.py", ".github/workflows/campaign-c3-voice.yml",
    "aethercartoon/canon.py", "aethercartoon/series_store.py", "aethercartoon/series_cli.py",
    "aethercartoon/canon_history.py", "tests/test_canon_history.py",
    "aethercartoon/canon_project.py", "tests/test_canon_project.py",
    "aethercartoon/cast_catalog.py", "aethercartoon/cast_catalog.mjs", "aethercartoon/cast_cli.py",
    "tests/test_cast_catalog.py", ".github/workflows/campaign-c5-catalog.yml", "docs/campaign-c/C5-CAST.md",
    "tests/test_canon.py", "docs/campaign-c/C4-CANON.md", "docs/campaign-c/C3-VOICE-EVIDENCE.md",
    "tests/test_narrative_planner.py", "docs/campaign-c/C3-NARRATIVE.md",
    "docs/campaign-c/C2-PROVIDERS.md",
    "aethercartoon/project_schema.py", "aethercartoon/project_store.py", "aethercartoon/project_cli.py",
    "aethercartoon/project_jobs.py", "aethercartoon/project_migration.py", "tests/test_project_lifecycle.py",
    "aethercartoon/cli.py",
    "tests/test_project_state.py", "docs/campaign-c/C0-EVIDENCE.md", "docs/campaign-c/C1-PROJECT.md",
    "docs/campaign-c/STATE.md", "scripts/ci/recovery_scope.py", ".github/workflows/ci.yml",
    ".github/workflows/campaign-c0.yml", "tests/test_ci_recovery_scope.py",
}


CLI_INSERT = "    from .project_cli import register as register_project\n    register_project(sub.add_parser(\"project\", help=\"local revisioned filmmaking projects\"))\n"


def additive_cli(before, after):
    return before.count("    return ap\n") == 1 and after == before.replace("    return ap\n", CLI_INSERT + "    return ap\n")


def additive_package_data(before, after):
    old='aethercartoon = ["probe.js", "probe_registry.js", "foundry_pin.mjs"]'
    new='aethercartoon = ["probe.js", "probe_registry.js", "foundry_pin.mjs", "cast_catalog.mjs"]'
    return before.count(old)==1 and after==before.replace(old,new)


def accepts_c1(paths, before, after, *, branch, base, event, cli_additive=False, package_additive=False):
    return (event == "pull_request" and branch == C0_BRANCH and base == C0_BASE
            and bool(paths) and set(paths) <= C1_ALLOWED and before == after
            and ("aethercartoon/cli.py" not in paths or cli_additive)
            and ("pyproject.toml" not in paths or package_additive)
            and after.get("dependencies", {}).get("character-skill-build", {}).get("commit") == CHARACTER)


def accepts_c0(paths, before, after, *, branch, base, event):
    """Only the exact C0 documentation/qualification branch and accepted base."""
    return (event == "pull_request" and branch == C0_BRANCH and base == C0_BASE
            and bool(paths) and set(paths) <= C0_ALLOWED and before == after
            and after.get("dependencies", {}).get("character-skill-build", {}).get("commit") == CHARACTER)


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
    c0 = False
    if branch == C0_BRANCH and os.environ.get("PR_BASE_SHA") == C0_BASE and os.environ.get("CI_EVENT") == "pull_request" and subprocess.run(
        ["git", "merge-base", "--is-ancestor", C0_BASE, head], cwd=ROOT, capture_output=True).returncode == 0:
        paths = git("diff", "--no-renames", "--name-only", C0_BASE, head).splitlines()
        before = json.loads(git("show", C0_BASE + ":aether.lock.json"))
        after = json.loads(git("show", head + ":aether.lock.json"))
        c0 = accepts_c0(paths, before, after, branch=branch, base=os.environ["PR_BASE_SHA"], event=os.environ["CI_EVENT"])
        # Raw blob equality also rules out formatting-only changes to the lock.
        c0 = c0 and git("rev-parse", C0_BASE + ":aether.lock.json") == git("rev-parse", head + ":aether.lock.json")
    c1 = False
    if branch == C0_BRANCH and os.environ.get("PR_BASE_SHA") == C0_BASE and os.environ.get("CI_EVENT") == "pull_request" and subprocess.run(
        ["git", "merge-base", "--is-ancestor", C1_BASE, head], cwd=ROOT, capture_output=True).returncode == 0:
        c1_paths = git("diff", "--no-renames", "--name-only", C1_BASE, head).splitlines()
        before = json.loads(git("show", C1_BASE + ":aether.lock.json"))
        after = json.loads(git("show", head + ":aether.lock.json"))
        cli_ok = additive_cli(git("show", C1_BASE + ":aethercartoon/cli.py"), git("show", head + ":aethercartoon/cli.py"))
        package_ok = additive_package_data(git("show", C1_BASE+":pyproject.toml"),git("show",head+":pyproject.toml"))
        c1 = accepts_c1(c1_paths, before, after, branch=branch, base=os.environ["PR_BASE_SHA"], event=os.environ["CI_EVENT"], cli_additive=cli_ok, package_additive=package_ok)
        c1 = c1 and git("rev-parse", C1_BASE + ":aether.lock.json") == git("rev-parse", head + ":aether.lock.json")
    print(json.dumps({"c1Scoped":c1, "c1Base":C1_BASE, "c1ChangedPaths":c1_paths if c1 else [],
        "c1PriorRun":"https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47190587507" if c1 else None,
        "c0Scoped":c0, "c0PriorRun":"https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47179897912" if c0 else None,
        "c0Deferred":["cold/warm and offline repeats; reused exact unchanged main runtime evidence"] if c0 else [],
        "recovery":scoped, "head":git("rev-parse",head), "base":C0_BASE if c0 else BASE, "changedPaths":paths,
        "mode":"c1-units-only-additive-project-layer" if c1 else ("c0-units-and-separate-two-render-pair" if c0 else ("units-and-offline-both-platforms" if scoped else "full-ci")),
        "priorRun":"https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47129452444",
        "notRerun":["cold/warm render jobs; passed on both platforms at base"] if scoped else [],
        "finalCampaignVerdict":"UNVERIFIED"}))


if __name__ == "__main__":
    main()
