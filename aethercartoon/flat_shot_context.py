"""Actual flat timing and provenance, and explicit frame-addressed visibility policy.

Policy observes the native director; it does not pretend turn hints are cuts at
arbitrary frames. No automatic exception/fallback or editorial approval.
"""
from __future__ import annotations

import copy
import subprocess
from pathlib import Path

from . import schema as S
from .config import AetherError
from .flat_camera import BRIDGE
from .offline_audit import audit_composition
from .project_schema import canonical, decode, digest, fields, ids, ident, sha, text
from .project_store import read_limited
from .probe import probe_composition
from .shot_plan import frame_count


def inspect_flat(comp: Path, fps: int, catalog, *, chrome: str) -> dict:
    comp=Path(comp)
    S.integer(fps,'flat fps',lo=15,hi=60)
    files=sorted(comp.rglob('*'))
    if len(files)>1024 or any(p.is_symlink() for p in (comp,*files)):
        raise AetherError('SHOT_COMPOSITION_FILE_LIMIT_OR_LINK')
    if audit_composition(comp):
        raise AetherError('SHOT_NETWORK_REFERENCE_REJECTED')
    inventory={};total=0
    for path in files:
        if path.is_file() and path.name!='.aether-compile.json':
            raw=read_limited(path,32*1024*1024);total+=len(raw)
            if total>128*1024*1024:raise AetherError('SHOT_COMPOSITION_SIZE_LIMIT')
            inventory[path.relative_to(comp).as_posix()]=sha(raw)
    root=getattr(catalog,'source_root',None)
    if root is None:raise AetherError('SHOT_TRUSTED_CATALOG_ROOT_REQUIRED')
    if inventory.get('character.slim.js')!=sha((root/'dist/character.slim.js').read_bytes()):
        raise AetherError('SHOT_FLAT_RUNTIME_CHANGED')
    page=read_limited(comp/'index.html',2*1024*1024).decode('utf-8')
    if list(comp.glob('foundry-world-*.json')):raise AetherError('SHOT_FLAT_MODE_REQUIRED')
    for meta in comp.glob('foundry-cast-*.json'):
        report=decode(read_limited(meta,8*1024*1024),8*1024*1024)
        request=[{'name':r['name'],'ref':r['ref'],'steps':[]} for r in report['rows']]
        if any('acting' in r for r in report['rows']):raise AetherError('SHOT_FLAT_ACTING_REBUILD_UNQUALIFIED')
        try:
            result=subprocess.run(['node',str(root/'foundry/b11-cast.mjs'),'compile'],cwd=root,
                                  input=canonical(request),capture_output=True,timeout=60,check=True)
            rebuilt=decode(result.stdout,8*1024*1024)
        except (OSError,subprocess.SubprocessError):raise AetherError('SHOT_NATIVE_CAST_REBUILD_FAILED') from None
        loader=meta.with_suffix('.js').name
        if (rebuilt['digest']!=report['digest'] or rebuilt['sources']!=report['sources'] or
                inventory.get(loader)!=report['digest'] or report['digest'] not in loader or page.count(loader)!=1):
            raise AetherError('SHOT_NATIVE_CAST_NOT_REPRODUCIBLE')
    if (comp/'studio-flat-camera.json').exists():
        receipt=decode(read_limited(comp/'studio-flat-camera.json',2*1024*1024))
        source=sha(BRIDGE.read_bytes());loader='studio-flat-camera-'+source+'.js'
        if (receipt['source_sha256']!=source or receipt['config_sha256']!=sha(canonical(receipt['config'])) or
                inventory.get(loader)!=source or page.count(loader)!=1):
            raise AetherError('SHOT_FLAT_BRIDGE_CHANGED')
    trace=probe_composition(comp,[0],chrome=chrome,framing=True)
    timings=decode(read_limited(comp/'timings.json',2*1024*1024))
    if abs(timings['duration']-trace['duration'])>1e-6:raise AetherError('SHOT_COMPILER_DURATION_MISMATCH')
    actors=sorted(r['host'] for r in trace['samples'][0]['framing'])
    events=[{'who':seq['host'],'kind':'speech' if step['name']=='speakCues' else 'action','action':step['name'],
             'start':step['start'],'end':step['start']+(step['speech'] if step.get('speech') is not None else step['duration'])}
            for seq in trace['sequences'] for step in seq['steps'] if not step['off']]
    value=sha(canonical(inventory))
    return {'scene_id':trace['composition'],'canvas':[trace['width'],trace['height']],
            'fps':fps,'frames':frame_count(trace['duration'],fps),'duration':trace['duration'],
            'actors':actors,'events':events,'catalog_sha256':catalog.sha256,'composition_sha256':value,
            'semantic_sha256':value,'cameraTrack':[], 'mode':'flat',
            'native_shots':trace['nativeShots'],'native_turns':trace.get('flatCamera')}


def visibility_plan(request: dict, context: dict) -> dict:
    fields(request,'schema_version scene_id composition_sha256 canvas fps shots','flat visibility request')
    if S.integer(request['schema_version'],'flat visibility schema')!=1:raise AetherError('FLAT_VISIBILITY_SCHEMA')
    ident(request['scene_id'],'flat scene ID');digest(request['composition_sha256'],'flat composition digest')
    canvas=S.arr(request['canvas'],'flat canvas',min_len=2,max_len=2)
    for n in canvas:S.integer(n,'flat canvas',lo=360,hi=3840)
    S.integer(request['fps'],'flat fps',lo=15,hi=60)
    for k in ('scene_id','composition_sha256','canvas','fps'):
        if request[k]!=context[k]:raise AetherError('FLAT_VISIBILITY_SOURCE_CHANGED: '+k)
    known=set(context['actors']);end=0;seen=set();rows=[]
    for i,source in enumerate(S.arr(request['shots'],'flat visibility shots',min_len=1,max_len=128)):
        p=f'flat visibility[{i}]'
        keys=set('id start_frame end_frame subjects offscreen region rationale'.split())
        S.obj(source,p,allowed=keys|{'occluded'},required=keys)
        row=copy.deepcopy(source);key=ident(row['id'],p+'.id')
        if key in seen:S.fail(p,'duplicate ID')
        seen.add(key)
        start=S.integer(row['start_frame'],p+'.start_frame',lo=0,hi=context['frames'])
        stop=S.integer(row['end_frame'],p+'.end_frame',lo=1,hi=context['frames'])
        if start!=end or stop<=start:S.fail(p,'requires full ordered coverage without overlap/gaps')
        end=stop
        on=ids(row['subjects'],p+'.subjects');off=ids(row['offscreen'],p+'.offscreen');occ=ids(row.get('occluded',[]),p+'.occluded')
        if not (set(on)|set(off)|set(occ))<=known or len(on+off+occ)!=len(set(on+off+occ)):
            S.fail(p,'unknown or conflicting visibility subjects')
        if row['region'] not in ('face','body','action'):S.fail(p,'unsupported measured region')
        text(row['rationale'],p+'.rationale',2000)
        for event in context['events']:
            if event['kind']=='speech' and max(start/context['fps'],event['start'])<min(stop/context['fps'],event['end']):
                # Detached narrators are intentionally absent from visible actor inventory.
                if event['who'] in known and event['who'] not in on+off+occ:S.fail(p,'speech requires explicit visibility policy')
        row.update(intent='native_flat',occluded=occ)
        rows.append(row)
    if end!=context['frames']:raise AetherError('FLAT_VISIBILITY_TIMELINE_INCOMPLETE')
    return {'schema_version':1,'adapter':'native-flat-visibility-v1','status':'PENDING_GEOMETRY',
            'request':copy.deepcopy(request),'source_context':copy.deepcopy(context),
            'catalog_sha256':context['catalog_sha256'],'shots':rows,'cameraTrack':[],
            'editorial_status':'UNVERIFIED'}
