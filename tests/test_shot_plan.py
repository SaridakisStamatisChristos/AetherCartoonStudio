"""Independent interval, authority and framing counterexamples for C6."""
import copy
from types import SimpleNamespace

import numpy as np
import pytest

from aethercartoon.config import AetherError
from aethercartoon.shot_plan import make_plan, sample_frames, milliseconds, validate_receipt
from aethercartoon.shot_verify import check_geometry, compare_pixels


def catalog():
    names = ('lateral_reveal', 'parallax_dolly', 'dolly_in', 'dolly_out', 'arc_reveal',
             'tilt_up', 'tilt_down', 'follow_mark')
    return SimpleNamespace(sha256='a'*64,
                           cameras={n:{'engine':'native_set', 'digest':'b'*64} for n in names},
                           environment=lambda *a, **k: None)


def context(frames=48):
    return {'scene_id':'scene-one', 'canvas':[1280,720], 'fps':24, 'frames':frames,
            'duration':frames/24, 'duration_ms_floor':frames*1000//24,
            'environment':{'schemaVersion':1, 'id':'park', 'assetDigest':'c'*64, 'aspect':'16:9','lighting':'day'},
            'actors':['mia','kai'], 'events':[], 'catalog_sha256':'a'*64,
            'composition_sha256':'d'*64, 'semantic_sha256':'e'*64, 'cameraTrack':[], 'mechanical':[]}


def shot(**changes):
    return {'id':'s1', 'start_frame':0, 'end_frame':48, 'intent':'two_shot', 'subjects':['mia','kai'],
            'offscreen':[], 'region':'face', 'lighting':'day', 'transition':{'kind':'cut','frames':0},
            'easing':'none', 'axis_side':1, 'screen_direction':1, 'rationale':'Keep both friends visible.', **changes}


def request(*rows):
    return {'schema_version':1, 'scene_id':'scene-one', 'canvas':[1280,720], 'fps':24, 'seed':7, 'shots':list(rows or [shot()])}


def trace(plan):
    return {'ok':True, 'composition':'scene-one', 'width':1280, 'height':720, 'samples':[
        {'t':frame/24, 'framing':[
            {'host':'mia', 'visible':True, 'regions':{'face':[200,100,100,100], 'body':[180,90,140,400]}},
            {'host':'kai', 'visible':True, 'regions':{'face':[600,100,100,100], 'body':[580,90,140,400]}}],
         'caption':{'visible':True, 'box':[300,630,680,50]}} for frame in sample_frames(plan)]}


def test_static_plan_is_deterministic_and_does_not_mutate_input():
    req, ctx = request(), context()
    before = copy.deepcopy((req,ctx))
    a = make_plan(catalog(),req,ctx)
    assert a == make_plan(catalog(),req,ctx)
    assert a['status'] == 'PENDING_GEOMETRY' and a['cameraTrack'] == []
    assert (req,ctx) == before
    assert sample_frames(a) == [0,6,12,18,24,30,36,42,47]
    validate_receipt(a,catalog())
    a['shots'][0]['subjects']=['mia']
    with pytest.raises(AetherError,match='TAMPERED'):
        validate_receipt(a,catalog())


@pytest.mark.parametrize('row,match', [
    (shot(start_frame=1), 'without gaps'),
    (shot(start_frame=True), 'integer'),
    (shot(end_frame=0), 'outside'),
    (shot(end_frame=47), 'INCOMPLETE'),
    (shot(intent='execute_javascript'), 'unknown declarative'),
    (shot(subjects=['mia']), 'exactly two'),
    (shot(subjects=['mia','missing']), 'unknown'),
    (shot(offscreen=['mia']), 'conflicting'),
    (shot(lighting='night'), 'compiled native'),
    (shot(region='magical_mask'), 'face, body or action'),
    (shot(transition={'kind':'fade','frames':2}), 'blends require'),
    (shot(easing='arbitraryCode()'), 'requires native easing'),
    (shot(code='delete files'), 'unknown key'),
])
def test_requests_fail_closed(row,match):
    with pytest.raises(AetherError, match=match):
        make_plan(catalog(),request(row),context())


def test_order_overlap_aspect_and_duplicate_boundaries():
    for rows in ([shot(end_frame=25),shot(id='s2',start_frame=24)],
                 [shot(end_frame=24),shot(start_frame=24)]):
        with pytest.raises(AetherError):
            make_plan(catalog(),request(*rows),context())
    req = request();req['canvas'] = [720,1280]
    with pytest.raises(AetherError, match='ASPECT'):
        make_plan(catalog(),req,context())


def test_precise_timing_shared_boundaries_and_last_frame_no_extension():
    ctx = context(49);ctx['duration']=2.01;ctx['duration_ms_floor']=2010
    rows = [shot(end_frame=25,intent='zoom_in',easing='native'),
            shot(id='s2',start_frame=25,end_frame=49,intent='zoom_out',easing='native')]
    p = make_plan(catalog(),request(*rows),ctx)
    assert p['cameraTrack'][0]['duration'] == 1.041
    assert p['cameraTrack'][1]['start'] == 1.041
    assert p['cameraTrack'][1]['duration'] == .969
    assert milliseconds(25,24) == 1041
    assert {24,25,48} <= set(sample_frames(p))


def test_seeded_choices_use_finite_actual_profiles():
    choices=set()
    req=request(shot(intent='pan',easing='native'))
    for seed in range(12):
        req['seed']=seed
        p=make_plan(catalog(),req,context())
        choices.add(p['cameraTrack'][0]['preset']['id'])
        assert p==make_plan(catalog(),req,context())
    assert choices=={'lateral_reveal','parallax_dolly'}


def test_fallback_is_not_self_approved_by_proposal_and_stale_ack_fails():
    req=request(shot(intent='close_up'))
    p=make_plan(catalog(),req,context())
    assert p['status']=='MISSING_CAPABILITY'
    approval=p['missing'][0]['approval_sha256']
    accepted=make_plan(catalog(),req,context(),approved_fallbacks=[approval])
    assert accepted['shots'][0]['intent']=='wide'
    assert accepted['warnings'][0]['code']=='APPROVED_WIDE_FALLBACK'
    req['shots'][0]['rationale']='A changed request.'
    with pytest.raises(AetherError,match='STALE_APPROVAL'):
        make_plan(catalog(),req,context(),approved_fallbacks=[approval])


def test_speech_policy_axis_warning_and_explicit_warning_ack():
    ctx=context();ctx['events']=[{'kind':'speech','who':'kai','start':.5,'end':1.5}]
    with pytest.raises(AetherError,match='active speaker'):
        make_plan(catalog(),request(shot(intent='wide',subjects=['mia'])),ctx)
    rows=[shot(end_frame=24),shot(id='s2',start_frame=24,axis_side=-1,screen_direction=-1)]
    p=make_plan(catalog(),request(*rows),ctx)
    assert {w['code'] for w in p['warnings']}=={'AXIS_CROSSING','SCREEN_DIRECTION_FLIP'}
    ack=[w['acknowledgement_sha256'] for w in p['warnings']]
    p=make_plan(catalog(),request(*rows),ctx,approved_warnings=ack)
    assert all(w['acknowledged'] for w in p['warnings'])


def test_trace_positive_and_wrong_subject_clipping_caption_controls():
    ctx=context();p=make_plan(catalog(),request(),ctx);t=trace(p)
    assert check_geometry(p,ctx,t)['status']=='PASS'
    for mutate,code in [
        (lambda s:s['framing'].pop(), 'REQUIRED_SUBJECT_UNMEASURABLE'),
        (lambda s:s['framing'][0]['regions'].update(face=[-4,100,100,100]), 'REQUIRED_SUBJECT_CLIPPED'),
        (lambda s:s['framing'][0]['regions'].update(face=[350,640,100,100]), 'CAPTION_SAFE_ZONE_CONFLICT'),
        (lambda s:s['caption'].update(box=[-1,630,680,50]), 'CAPTION_CLIPPED')]:
        bad=copy.deepcopy(t);mutate(bad['samples'][len(bad['samples'])//2])
        result=check_geometry(p,ctx,bad)
        assert result['status']=='FAIL' and code in {f['code'] for f in result['findings']}


def test_missing_intermediate_or_changed_composition_never_passes():
    ctx=context();p=make_plan(catalog(),request(),ctx);t=trace(p)
    t['samples'].pop(2)
    with pytest.raises(AetherError,match='COVERAGE'):
        check_geometry(p,ctx,t)
    for key in ('semantic_sha256','frames','cameraTrack'):
        changed=copy.deepcopy(ctx);changed[key]='changed'
        with pytest.raises(AetherError):
            check_geometry(p,changed,trace(p))


def test_offscreen_policy_and_measured_screen_order_flip():
    ctx=context();req=request(shot(intent='wide',subjects=['mia'],offscreen=['kai']))
    p=make_plan(catalog(),req,ctx);t=trace(p)
    assert check_geometry(p,ctx,t)['status']=='FAIL'
    for sample in t['samples']:
        sample['framing'][1]['visible']=False
    assert check_geometry(p,ctx,t)['status']=='PASS'
    p=make_plan(catalog(),request(),ctx);t=trace(p)
    t['samples'][-1]['framing'][0]['regions']['face']=[900,100,100,100]
    result=check_geometry(p,ctx,t)
    assert result['status']=='PASS' and result['warnings'][0]['code']=='MEASURED_SCREEN_ORDER_FLIP'


def test_raster_oracle_rejects_shift_and_low_information_controls():
    y,x=np.indices((40,60));ref=((x//6+y//4)%2*200+20).astype(np.uint8)
    assert compare_pixels(ref,ref+1)['status']=='PASS'
    assert compare_pixels(ref,np.roll(ref,3,axis=1))['status']=='FAIL'
    assert compare_pixels(np.zeros_like(ref),np.zeros_like(ref))['status']=='UNVERIFIED'
    with pytest.raises(AetherError,match='SHAPE'):
        compare_pixels(ref,ref[:,:-1])
