"""Studio ingress for native flat turn shots rejected by the pinned Foundry parser.

Only camera hints are removed from the native compiler input. The browser bridge
restores those data hints before calling the unchanged native conversation SDK.
Speech/action timing, camera targets and easing remain native, not reimplemented.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from .config import AetherError
from .project_schema import canonical, sha
from . import schema as S

BRIDGE = Path(__file__).with_name('flat_camera.js')
CALL = 'VGCharacter.conversation(['


def prepare(scene: dict) -> tuple[dict, dict | None]:
    pinned = {c['name'] for c in scene['characters'] if 'foundry' in c}
    turns = scene['script']
    options=scene.get('camera')
    extra_options=isinstance(options,dict) and bool(set(options)-{'kind'})
    if not extra_options and not any(t.get('who') in pinned and 'shot' in t for t in turns):
        return scene, None
    # Native expansion (seated pets, partner turns, parallel narrator folding)
    # changes turn addresses. Do not silently restore a hint on a different turn.
    if (any(k in scene for k in ('set', 'foundryEnvironment', 'cameraTrack')) or
            scene.get('layout', 'conversation') not in ('conversation',) or
            any(set(t)-{'who', 'do', 'say', 'audio', 'dur', 'shot'} for t in turns) or
            any(c.get('seated') or c.get('enter') for c in scene['characters'])):
        raise AetherError('FLAT_BRIDGE_SCENE_UNSUPPORTED: requires sequential flat turns without native expansion')
    for t in turns:
        for step in t.get('do', []):
            if isinstance(step, list) and any(isinstance(v, str) and v.startswith('@') for v in step[1:]):
                raise AetherError('FLAT_BRIDGE_PARTNER_EXPANSION_UNQUALIFIED')
    native = copy.deepcopy(scene)
    narrators = {c['name'] for c in scene['characters'] if c.get('narrator')}
    rows = []
    for original, lowered in zip(turns, native['script']):
        row = {'who': original['who']}
        if original['who'] in narrators:
            row['narrator'] = True
        if 'shot' in original:
            row['shot'] = lowered.pop('shot')
        rows.append(row)
    config = {'schema_version': 1, 'turns': rows}
    if isinstance(options,dict):
        validate_camera(options)
        extra={k:v for k,v in options.items() if k!='kind'}
        if extra:
            config['camera']=extra
            native['camera']={k:v for k,v in options.items() if k=='kind'}
    return native, config


def validate_camera(options: dict) -> None:
    S.obj(options,'flat native camera',allowed={'kind','duration','lead','wide','fill','centerY'})
    if 'kind' in options and options['kind'] not in ('face','chest','full'):
        S.fail('flat native camera.kind','requires face, chest or full')
    for k,lo,hi in (('duration',0,1.5),('lead',0,.6),('fill',.2,.82),('centerY',.2,.5)):
        if k in options:S.number(options[k],'flat native camera.'+k,lo=lo,hi=hi)
    if 'wide' in options:S.boolean(options['wide'],'flat native camera.wide')


def identity(config: dict) -> dict:
    return {'version': 1, 'source_sha256': sha(BRIDGE.read_bytes()),
            'adapter_sha256':sha(Path(__file__).read_bytes()), 'config_sha256': sha(canonical(config))}


def install(comp: Path, config: dict) -> None:
    page = (comp/'index.html').read_text(encoding='utf-8')
    if page.count(CALL) != 1 or page.count('</body>') != 1:
        raise AetherError('FLAT_BRIDGE_COMPILER_SHAPE_CHANGED')
    raw = BRIDGE.read_bytes()
    name = 'studio-flat-camera-' + sha(raw) + '.js'
    # Config is data; escape HTML script delimiters even though names/shot enums
    # have already passed screenplay validation. Never emit authored code.
    data = json.dumps(config, ensure_ascii=True, allow_nan=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    call = 'AetherFlatCamera.conversation(VGCharacter, ' + data + ', ['
    page = page.replace(CALL, call, 1)
    tag = '<script src="character.slim.js"></script>'
    if page.count(tag) != 1:
        raise AetherError('FLAT_BRIDGE_RUNTIME_SHAPE_CHANGED')
    page = page.replace(tag, tag+'\n  <script src="'+name+'"></script>', 1)
    (comp/name).write_bytes(raw)
    (comp/'studio-flat-camera.json').write_bytes(canonical({'config': config, **identity(config)}))
    (comp/'index.html').write_text(page, encoding='utf-8', newline='\n')


def verify_install(comp: Path, config: dict, chrome: str) -> None:
    from .probe import probe_composition
    observed = probe_composition(comp, [0], chrome=chrome, framing=True)
    receipt = observed.get('flatCamera')
    if not receipt or len(receipt['turns']) != len(config['turns']):
        raise AetherError('FLAT_BRIDGE_NOT_EXECUTED')
    if observed['timelineDuration'] > observed['duration'] + 1e-6:
        raise AetherError('FLAT_BRIDGE_EXTENDS_COMPILED_SCENE')
    timings = json.loads((comp/'timings.json').read_text(encoding='utf-8'))
    lines = sorted((step['start'], step['start']+step['speech'])
                   for seq in observed['sequences'] for step in seq['steps'] if step['name']=='speakCues')
    expected = sorted((line['start'], line['end']) for line in timings['lines'])
    if len(lines) != len(expected) or any(abs(a-c) > .001 or abs(b-d) > .001 for (a,b),(c,d) in zip(lines,expected)):
        raise AetherError('FLAT_BRIDGE_SPEECH_TIMING_CHANGED')
