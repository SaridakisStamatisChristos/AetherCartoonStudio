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
