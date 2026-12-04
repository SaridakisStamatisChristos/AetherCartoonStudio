"""Receipt identity tests with synthetic files; mocks are not media acceptance."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from aethercartoon import shot_context as C
from aethercartoon.config import AetherError


def composition(root):
    root.mkdir()
    loader=b'// explicitly synthetic narrow receipt fixture\n'
    h=hashlib.sha256(loader).hexdigest()
    (root/f'foundry-world-{h}.js').write_bytes(loader)
    world={'digest':h,'sources':['a'*64],'selection':{'id':'park'},'mechanical':[],'cameraTrack':[]}
    (root/f'foundry-world-{h}.json').write_text(json.dumps(world))
    (root/'index.html').write_text(f'<div data-composition-id="scene-one" data-duration="2" data-width="1280" data-height="720"><script src="foundry-world-{h}.js"></script></div>')
    (root/'timings.json').write_text('{"duration":2}')
    return world


def test_cache_bookkeeping_is_not_rendered_composition_identity(tmp_path,monkeypatch):
    comp=tmp_path/'comp';composition(comp)
    monkeypatch.setattr(C,'verify_native_world',lambda *a:None)
    monkeypatch.setattr(C,'probe_composition',lambda *a,**k:{'duration':2,'composition':'scene-one','width':1280,'height':720,'foundryRigs':[],'sequences':[]})
    cat=SimpleNamespace(sha256='b'*64)
    (comp/'.aether-compile.json').write_text('{"key":"cache-only"}')
    before=C.inspect_composition(comp,24,cat,chrome='synthetic')
    (comp/'.aether-compile.json').unlink()
    after=C.inspect_composition(comp,24,cat,chrome='synthetic')
    assert before['composition_sha256']==after['composition_sha256']
    assert before['semantic_sha256']==after['semantic_sha256']
    (comp/'timings.json').write_text('{"duration":2,"changed":true}')
    changed=C.inspect_composition(comp,24,cat,chrome='synthetic')
    assert changed['composition_sha256']!=after['composition_sha256']
    assert changed['semantic_sha256']!=after['semantic_sha256']


def test_a_self_consistent_loader_hash_cannot_replace_the_native_program(tmp_path,monkeypatch):
    world=composition(tmp_path/'comp')
    expected=copy.deepcopy(world)
    monkeypatch.setattr(C.subprocess,'run',lambda *a,**k:SimpleNamespace(stdout=json.dumps(expected).encode()))
    cat=SimpleNamespace(source_root=tmp_path)
    C.verify_native_world(world,1280,720,cat)
    malicious=copy.deepcopy(world);malicious['digest']='f'*64
    with pytest.raises(AetherError,match='NOT_REPRODUCIBLE'):
        C.verify_native_world(malicious,1280,720,cat)
