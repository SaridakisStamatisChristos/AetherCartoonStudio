"""C6 flat intent lowering through A's existing native turn-shot interface.

Produces a separate A-compatible draft, never executes a provider/render and
never edits the source. Timing/framing must be measured after actual compilation.
"""
from __future__ import annotations

import copy

from . import schema as S, screenplay
from .config import AetherError
from .project_schema import canonical, digest, fields, ident, ids, sha, text


def lower_flat(catalog, document: dict, library: dict, request: dict) -> dict:
    fields(request,'schema_version scene_id document_sha256 library_sha256 shots','flat shot request')
    if S.integer(request['schema_version'],'flat shot schema')!=1:
        raise AetherError('FLAT_SHOT_SCHEMA_VERSION')
    if digest(request['document_sha256'],'source document digest')!=sha(canonical(document)):
        raise AetherError('FLAT_SHOT_SOURCE_CHANGED')
    if digest(request['library_sha256'],'source library digest')!=sha(canonical(library)):
        raise AetherError('FLAT_SHOT_LIBRARY_CHANGED')
    screenplay.parse(document,None,library=library)
    result=copy.deepcopy(document)
    sid=ident(request['scene_id'],'flat scene ID')
    scene=next((s for s in result['scenes'] if s.get('id')==sid),None)
    if scene is None or 'foundryEnvironment' in scene:
        raise AetherError('FLAT_SHOT_SCENE_MODE')
    cast={r if isinstance(r,str) else r['name'] for r in scene['characters']}
    narrators={name for name in cast if library[name].get('narrator')}
    # The current pinned Foundry scene compiler rejects per-turn shot options,
    # even though its browser SDK has flat camera functions. Do not equate SDK
    # availability with admission through A's actual compiler bridge.
    if any('foundry' in library[name] for name in cast):
        return {'schema_version':1,'adapter':'native-flat-turn-v1','status':'MISSING_CAPABILITY',
                'catalog_sha256':catalog.sha256,'ace_revision':catalog.commit,
                'request_sha256':sha(canonical(request)),
                'missing':[{'code':'FOUNDRY_TURN_CAMERA_BRIDGE_REQUIRED',
                            'reason':'Pinned Foundry turn admission excludes shot; a separate Studio SDK adapter is required'}],
                'timing_status':'UNVERIFIED','framing_status':'UNVERIFIED','editorial_status':'UNVERIFIED'}
    seen,addresses,records,missing=set(),set(),[],[]
    all_static=True
    for i,row in enumerate(S.arr(request['shots'],'flat shots',min_len=1,max_len=128)):
        p=f'flat shots[{i}]'
        fields(row,'id turn_index intent subjects rationale',p)
        key=ident(row['id'],p+'.id')
        index=S.integer(row['turn_index'],p+'.turn_index',lo=0,hi=len(scene['script'])-1)
        if key in seen or index in addresses:
            S.fail(p,'duplicate shot ID or turn address')
        seen.add(key);addresses.add(index)
        subjects=ids(row['subjects'],p+'.subjects')
        if not set(subjects)<=cast or set(subjects)&narrators:
            S.fail(p+'.subjects','requires visible cast; a narrator cannot be a framing target')
        text(row['rationale'],p+'.rationale',2000)
        turn=scene['script'][index]
        if 'together' in turn:
            missing.append({'shot':key,'code':'FLAT_PARALLEL_TURN_MAPPING_UNQUALIFIED'})
            continue
        intent=S.string(row['intent'],p+'.intent')
        if intent in ('medium','close_up','full'):
            if subjects!=[turn['who']] or turn['who'] in narrators:
                missing.append({'shot':key,'code':'FLAT_SIZED_TARGET_MUST_BE_CURRENT_ACTOR'})
                continue
            native={'medium':'chest','close_up':'face','full':'full'}[intent]
        elif intent=='reaction':
            if len(subjects)!=1 or subjects==[turn['who']]:
                S.fail(p+'.subjects','reaction requires one different visible listener')
            native=subjects
        elif intent=='two_shot':
            if len(subjects)!=2:
                S.fail(p+'.subjects','two_shot needs exactly two ordered subjects')
            native=subjects
        elif intent in ('wide','establishing'):
            native='wide'
        elif intent=='static':
            native=False
        elif intent in ('insert','over_shoulder','tracking','pan','zoom_in','zoom_out','arc','tilt_up','tilt_down'):
            missing.append({'shot':key,'code':'FLAT_NATIVE_TURN_PRIMITIVE_UNAVAILABLE','intent':intent})
            continue
        else:
            S.fail(p+'.intent','unknown flat camera intent')
        turn['shot']=native
        all_static=all_static and native is False
        records.append({'id':key,'turn_index':index,'intent':intent,'subjects':subjects,
                        'native_shot':native,'rationale':row['rationale']})
    if addresses!=set(range(len(scene['script']))):
        raise AetherError('FLAT_SHOT_TIMELINE_INCOMPLETE')
    # Named reaction/pair targets use the native face default; individual medium
    # and full shots override their kind explicitly. No guessed b10 profile pin.
    scene['camera']=False if all_static and len(addresses)==len(scene['script']) else {'kind':'face'}
    screenplay.parse(result,None,library=library)
    return {'schema_version':1,'adapter':'native-flat-turn-v1',
            'status':'MISSING_CAPABILITY' if missing else 'PENDING_COMPILE',
            'catalog_sha256':catalog.sha256,'ace_revision':catalog.commit,'request_sha256':sha(canonical(request)),
            'source_document_sha256':request['document_sha256'],'library_sha256':request['library_sha256'],
            'document':result,'document_sha256':sha(canonical(result)),'shots':records,'missing':missing,
            'timing_status':'UNVERIFIED','framing_status':'UNVERIFIED','editorial_status':'UNVERIFIED',
            'limits':['Native director owns measured transition timing/easing; this is not arbitrary frame-addressed lowering',
                      'Named reaction and two-shot targets use shared face framing, not a claimed b10 chest preset',
                      'Native avoid can widen a shot; actual targets and captions require compiled-frame checks',
                      'Pending compile/framing approval; this proposal is not permission to render']}
