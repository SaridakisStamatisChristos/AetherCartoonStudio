import copy

import pytest

from scripts.ci.recovery_scope import accepts, CHARACTER


def lock():
    return {"dependencies":{"character-skill-build":{"commit":"1"*40,"origin":"fixture"}},"ffmpeg":{"version":"9.1"}}


def test_clone_recovery_and_exact_character_candidate_are_scoped():
    before, after = lock(), lock()
    assert accepts(["install.ps1","tests/test_installer.py"], before, after)
    after["dependencies"]["character-skill-build"]["commit"] = CHARACTER
    assert accepts(["aether.lock.json","install.ps1"], before, after)
    assert before == lock()  # classification does not mutate source expectations


@pytest.mark.parametrize("path", ["aethercartoon/pipeline.py","aethercartoon/avaudio.py","unknown","docs/../aethercartoon/probe.js"])
def test_runtime_or_unknown_changes_force_full_ci(path):
    assert not accepts(["install.ps1",path], lock(), lock())


def test_empty_scope_or_other_lock_changes_force_full_ci():
    assert not accepts([],lock(),lock())
    for edit in (lambda x:x["ffmpeg"].update(version="10"),
                 lambda x:x["dependencies"]["character-skill-build"].update(commit="2"*40),
                 lambda x:x["dependencies"]["character-skill-build"].update(origin="different")):
        changed = copy.deepcopy(lock())
        edit(changed)
        assert not accepts(["aether.lock.json"],lock(),changed)


def test_c0_scope_requires_exact_base_branch_and_unchanged_lock():
    from scripts.ci.recovery_scope import accepts_c0, C0_BASE, C0_BRANCH
    current = lock()
    current["dependencies"]["character-skill-build"]["commit"] = CHARACTER
    kwargs = dict(branch=C0_BRANCH, base=C0_BASE, event="pull_request")
    assert accepts_c0(["AGENTS.md", "scripts/campaign_c/c0_pair.py"], current, current, **kwargs)
    for path in ("aethercartoon/pipeline.py", "aether.lock.json", "tests/test_integration.py", "scripts/unknown.py"):
        assert not accepts_c0(["AGENTS.md", path], current, current, **kwargs)
    for override in (dict(branch="main"), dict(base="0"*40), dict(event="workflow_dispatch")):
        assert not accepts_c0(["AGENTS.md"], current, current, **(kwargs | override))
    changed = copy.deepcopy(current)
    changed["ffmpeg"]["version"] = "10"
    assert not accepts_c0(["AGENTS.md"], current, changed, **kwargs)
    assert not accepts_c0([], current, current, **kwargs)


def test_c1_additive_scope_does_not_cover_production_or_lock_edits():
    from scripts.ci.recovery_scope import accepts_c1, C0_BASE, C0_BRANCH
    current=lock()
    current["dependencies"]["character-skill-build"]["commit"]=CHARACTER
    kwargs=dict(branch=C0_BRANCH,base=C0_BASE,event="pull_request")
    assert accepts_c1(["aethercartoon/project_store.py","tests/test_project_state.py"],current,current,**kwargs)
    for path in ("aethercartoon/cli.py","aethercartoon/pipeline.py","aether.lock.json","scripts/campaign_c/c0_pair.py","tests/test_integration.py"):
        assert not accepts_c1(["aethercartoon/project_store.py",path],current,current,**kwargs)
    assert not accepts_c1(["aethercartoon/project_store.py"],current,current,**(kwargs|dict(event="workflow_dispatch")))
    changed=copy.deepcopy(current)
    changed["ffmpeg"]["version"]="10"
    assert not accepts_c1(["aethercartoon/project_store.py"],current,changed,**kwargs)


def test_c1_cli_guard_exact_insertion():
    from scripts.ci.recovery_scope import additive_cli, CLI_INSERT, accepts_c1, C0_BASE, C0_BRANCH
    before = "def build_parser():\n    return ap\n"
    assert additive_cli(before, before.replace("    return ap\n",CLI_INSERT+"    return ap\n"))
    assert not additive_cli(before, before+"# changed\n")
    current=lock()
    current["dependencies"]["character-skill-build"]["commit"]=CHARACTER
    kw=dict(branch=C0_BRANCH,base=C0_BASE,event="pull_request")
    assert not accepts_c1(["aethercartoon/cli.py"],current,current,**kw)
    assert accepts_c1(["aethercartoon/cli.py"],current,current,cli_additive=True,**kw)


def test_c5_package_guard_allows_only_catalog_data_inclusion():
    from scripts.ci.recovery_scope import additive_package_data, accepts_c1, C0_BASE, C0_BRANCH
    before='aethercartoon = ["probe.js", "probe_registry.js", "foundry_pin.mjs"]\n'
    after=before.replace('"foundry_pin.mjs"','"foundry_pin.mjs", "cast_catalog.mjs"')
    assert additive_package_data(before,after)
    assert not additive_package_data(before,after+'requires-python = ">=3.12"\n')
    current=lock();current["dependencies"]["character-skill-build"]["commit"]=CHARACTER
    kw=dict(branch=C0_BRANCH,base=C0_BASE,event="pull_request")
    assert not accepts_c1(["pyproject.toml"],current,current,**kw)
    assert accepts_c1(["pyproject.toml"],current,current,package_additive=True,**kw)


def test_c2_additive_provider_modules_stay_scoped():
    from scripts.ci.recovery_scope import accepts_c1, C0_BASE, C0_BRANCH
    current=lock()
    current["dependencies"]["character-skill-build"]["commit"]=CHARACTER
    kwargs=dict(branch=C0_BRANCH,base=C0_BASE,event="pull_request")
    assert accepts_c1(["aethercartoon/creative_provider.py","aethercartoon/provider_http.py"],current,current,**kwargs)
    assert not accepts_c1(["aethercartoon/creative_provider.py","aethercartoon/pipeline.py"],current,current,**kwargs)
