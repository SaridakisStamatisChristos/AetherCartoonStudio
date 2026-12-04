"""Read-only C6 context from a trusted local A-compiled composition.

Loading compiled HTML has A's local-project trust boundary; it is not an
untrusted-code sandbox. No provider or production render is invoked here.
"""
from __future__ import annotations

import copy
from fractions import Fraction
from pathlib import Path
import re
import subprocess

from .config import AetherError
from .project_schema import canonical, decode, sha
from .project_store import read_limited
from .probe import probe_composition
from .shot_plan import frame_count
from . import schema as S
from .offline_audit import audit_composition
from .expect import parse_composition


def verify_native_world(world: dict, width: int, height: int, catalog) -> None:
    """Rebuild the claimed loader before executing it; a self-hash isn't provenance."""
    root=getattr(catalog,'source_root',None)
    if root is None:
        raise AetherError('SHOT_TRUSTED_CATALOG_ROOT_REQUIRED')
    actors=[]
    for row in world.get('mechanical',[]):
        keys=('name','ref','mark','height','steps') if 'steps' in row else ('name','ref','mark','height','start','duration','action')
        actors.append({k:row[k] for k in keys})
    track=[dict(row,start=row['start']/1000,duration=row['duration']/1000) for row in world.get('cameraTrack',[])]
    request={'environment':world['selection'],'mechanical':actors,'width':width,'height':height,'cameraTrack':track}
    try:
        result=subprocess.run(['node',str(root/'foundry/b117-world.mjs'),'compile'],cwd=root,
                              input=canonical(request),capture_output=True,timeout=60,check=True)
        expected=decode(result.stdout,8*1024*1024)
    except (OSError,subprocess.SubprocessError):
        raise AetherError('SHOT_NATIVE_LOADER_REBUILD_FAILED') from None
    if expected['digest']!=world['digest'] or expected['sources']!=world['sources']:
        raise AetherError('SHOT_NATIVE_LOADER_NOT_REPRODUCIBLE')


def inspect_composition(comp: Path, fps: int, catalog, *, chrome: str) -> dict:
    comp = Path(comp)
    S.integer(fps, 'compiled fps', lo=15, hi=60)
    if audit_composition(comp):
        raise AetherError('SHOT_NETWORK_REFERENCE_REJECTED')
    files = sorted(comp.rglob('*'))
    if len(files) > 1024 or any(p.is_symlink() for p in (comp, *files)):
        raise AetherError("SHOT_COMPOSITION_FILE_LIMIT_OR_LINK")
    inventory, total, world, world_name = {}, 0, None, None
    for path in files:
        if not path.is_file():
            continue
        raw = read_limited(path, 32 * 1024 * 1024)
        total += len(raw)
        if total > 128 * 1024 * 1024:
            raise AetherError("SHOT_COMPOSITION_SIZE_LIMIT")
        name = path.relative_to(comp).as_posix()
        inventory[name] = sha(raw)
        if re.fullmatch(r'foundry-world-[0-9a-f]{64}\.json', name):
            if world is not None:
                raise AetherError("SHOT_AMBIGUOUS_NATIVE_WORLD")
            world, world_name = decode(raw, 8 * 1024 * 1024), name
    if world is None:
        from .flat_shot_context import inspect_flat
        return inspect_flat(comp,fps,catalog,chrome=chrome)
    loader = world_name[:-5] + '.js'
    if loader not in inventory or inventory[loader] != world['digest'] or world['digest'] not in loader:
        raise AetherError("SHOT_WORLD_LOADER_DIGEST_MISMATCH")
    page = read_limited(comp / 'index.html', 2 * 1024 * 1024).decode('utf-8')
    if page.count(loader) != 1:
        raise AetherError("SHOT_WORLD_LOADER_REFERENCE_MISMATCH")
    compiled=parse_composition(comp/'index.html')
    verify_native_world(world,int(compiled['width']),int(compiled['height']),catalog)
    # Bind every non-camera compiled input. Replacing just the pinned world
    # loader must not authorize changed dialogue, actions, identities or assets.
    semantic = {k:v for k,v in inventory.items() if k not in {world_name, loader, 'index.html', '.aether-compile.json'}}
    neutral = page.replace(loader, 'foundry-world-CAMERA.js')
    neutral = re.sub(r'<!-- scene\.py:[0-9a-f]+ -->', '<!-- scene.py:CAMERA -->', neutral)
    semantic['index.html'] = sha(neutral.encode('utf-8'))
    semantic['native_world'] = sha(canonical({k:v for k,v in world.items() if k not in {'cameraTrack', 'digest'}}))
    observed = probe_composition(comp, [0], chrome=chrome, pose=True, framing=True)
    timings = decode(read_limited(comp / 'timings.json', 2 * 1024 * 1024))
    if abs(float(timings['duration']) - observed['duration']) > 1e-6:
        raise AetherError("SHOT_COMPILER_DURATION_MISMATCH")
    actors = sorted({row['host'] for row in observed['foundryRigs']})
    events = []
    for seq in observed['sequences']:
        for step in seq['steps']:
            if step['off']:
                continue
            start = step['start']
            events.append({'who':seq['host'], 'kind':'speech' if step['name'] == 'speakCues' else 'action',
                           'action':step['name'], 'start':start,
                           'end':start + (step['speech'] if step.get('speech') is not None else step['duration'])})
    mechanical = [{'name':row['name'], 'steps':row.get('steps', [])} for row in world.get('mechanical', [])]
    return {'scene_id':observed['composition'], 'canvas':[observed['width'], observed['height']],
            'fps':fps, 'frames':frame_count(observed['duration'], fps), 'duration':observed['duration'],
            'duration_ms_floor':int(Fraction(str(observed['duration'])) * 1000),
            'environment':copy.deepcopy(world['selection']), 'actors':actors, 'events':events,
            'mechanical':mechanical, 'catalog_sha256':catalog.sha256,
            'composition_sha256':sha(canonical({k:v for k,v in inventory.items() if k!='.aether-compile.json'})),
            'semantic_sha256':sha(canonical(semantic)),
            'cameraTrack':[dict(row, start=row['start']/1000, duration=row['duration']/1000) for row in world.get('cameraTrack', [])]}
