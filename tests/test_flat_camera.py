"""Narrow bridge/visibility counterexamples, independent of user's media."""
import copy
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from aethercartoon import flat_camera as B
from aethercartoon.config import AetherError
from aethercartoon.flat_shot_context import visibility_plan
from aethercartoon.project_schema import canonical,sha
from aethercartoon.shot_visibility import visibility_metrics


def scene():
    return {'characters':[{'name':'mia','foundry':{}},{'name':'kai','id':'vet'}],
            'script':[{'who':'mia','say':'Hello.','shot':'face'},{'who':'kai','do':['wave'],'shot':['mia']}]}


def test_bridge_strips_only_hints_and_hashes_executed_inputs(tmp_path,monkeypatch):
    sc=scene();before=copy.deepcopy(sc);native,config=B.prepare(sc)
    assert sc==before
    assert native==dict(sc,script=[{k:v for k,v in t.items() if k!='shot'} for t in sc['script']])
    a=B.identity(config)
    changed=copy.deepcopy(config);changed['turns'][0]['shot']='wide'
    assert B.identity(changed)!=a
    source=tmp_path/'bridge.js';source.write_bytes(B.BRIDGE.read_bytes()+b'\n// changed')
    monkeypatch.setattr(B,'BRIDGE',source)
    assert B.identity(config)!=a


@pytest.mark.parametrize('bad',[
    lambda s:s.update(set={}),lambda s:s.update(layout='presenter'),
    lambda s:s['script'].append({'together':[{'who':'kai','do':['wave']}]}),
    lambda s:s['script'][0].update(do=[['handshake','@kai']]),
    lambda s:s['characters'][0].update(seated=True)])
def test_native_expansion_is_rejected_before_publication(bad):
    sc=scene();bad(sc)
    with pytest.raises(AetherError):B.prepare(sc)


def test_legacy_or_no_foundry_hints_bypass_bridge():
    sc=scene();sc['script'][0].pop('shot')
    assert B.prepare(sc)==(sc,None)


def test_sdk_camera_options_bypass_only_native_parser_and_remain_bounded():
    sc=scene();sc['camera']={'kind':'face','duration':0,'lead':.25}
    native,config=B.prepare(sc)
    assert native['camera']=={'kind':'face'}
    assert config['camera']=={'duration':0,'lead':.25}
    for opts in ({'duration':True},{'duration':-1},{'fill':5},{'code':'unsafe'}):
        bad=copy.deepcopy(sc);bad['camera']=opts
        with pytest.raises(AetherError):B.prepare(bad)


def test_install_fixed_anchor_and_data_only_code(tmp_path):
    native,config=B.prepare(scene())
    page='<script src="character.slim.js"></script><script>const talk = VGCharacter.conversation([], {});</script></body>'
    (tmp_path/'index.html').write_text(page)
    B.install(tmp_path,config)
    assert 'AetherFlatCamera.conversation(VGCharacter,' in (tmp_path/'index.html').read_text()
    assert len(list(tmp_path.glob('studio-flat-camera-*.js')))==1
    assert json.loads((tmp_path/'studio-flat-camera.json').read_text())['config']==config
    with pytest.raises(AetherError,match='SHAPE_CHANGED'):B.install(tmp_path,config)


def test_native_sdk_receives_rig_targets_and_literal_false_without_global_patching():
    # This is a narrow JS transport test, not a native/media acceptance substitute.
    js=r'''
const window=globalThis;
const mia={host:{id:'mia',isConnected:true},shotBox(){}};
const kai={host:{id:'kai',isConnected:true},shotBox(){}};
let received;
const runtime={conversation(e,o){received=e;return {turns:e.map(()=>({start:0,end:1}))};}};
'''+B.BRIDGE.read_text()+r'''
const original=runtime.conversation;
const config={schema_version:1,turns:[{who:'mia',shot:['kai']},{who:'kai',shot:false}]};
AetherFlatCamera.conversation(runtime,config,[[mia,'wave'],[kai,'wave']],{});
if(received[0].shot[0]!==kai||received[1].shot!==false||runtime.conversation!==original)throw Error('mapping');
for(const bad of [{...config,turns:[]},{...config,turns:[{who:'wrong'},{who:'kai'}]},
 {...config,turns:[{who:'mia',shot:['missing']},{who:'kai'}]},
 {...config,turns:[{who:'mia',shot:true},{who:'kai'}]}]){
 let rejected=false;try{AetherFlatCamera.conversation(runtime,bad,[[mia,'wave'],[kai,'wave']],{});}catch(e){rejected=true;}
 if(!rejected)throw Error('unsafe mapping accepted');
}
'''
    subprocess.run(['node','-e',js],check=True,capture_output=True)


def context():
    return {'scene_id':'one','canvas':[1920,1080],'fps':24,'frames':48,
            'composition_sha256':'a'*64,'catalog_sha256':'b'*64,'actors':['mia','kai'],'events':[{'who':'mia','kind':'speech','start':.5,'end':1.5}]}


def request():
    ctx=context()
    return {'schema_version':1,**{k:ctx[k] for k in ('scene_id','canvas','fps','composition_sha256')},
            'shots':[{'id':'one','start_frame':0,'end_frame':48,'subjects':['kai'],'offscreen':['mia'],
                      'region':'face','rationale':'Intentionally watch the listener.'}]}


def test_visibility_policy_requires_exact_timing_inputs_and_explicit_speaker_disposition():
    req=request();plan=visibility_plan(req,context())
    assert plan['shots'][0]['offscreen']==['mia']
    for kind in ('digest','aspect','zero','gap','speaker','conflict'):
        bad=copy.deepcopy(req)
        if kind=='digest':bad['composition_sha256']='b'*64
        elif kind=='aspect':bad['canvas']=[1080,1920]
        elif kind=='zero':bad['shots'][0]['end_frame']=0
        elif kind=='gap':bad['shots'][0]['start_frame']=1
        elif kind=='speaker':bad['shots'][0]['offscreen']=[]
        else:bad['shots'][0]['occluded']=['mia']
        with pytest.raises(AetherError):visibility_plan(bad,context())


def test_raster_visibility_rejects_occlusion_and_preserves_explicit_occlusion():
    background=np.zeros((40,60),np.uint8);isolated=background.copy();isolated[5:35,10:50]=200
    assert visibility_metrics(isolated,background,isolated,background)['status']=='PASS'
    for fraction in (0,.5):
        covered=isolated.copy();covered[:,:int(60*(1-fraction))]=0
        assert visibility_metrics(covered,background,isolated,background)['status']=='FAIL'
    assert visibility_metrics(background,background,isolated,background,policy='occluded')['status']=='PASS'
    assert visibility_metrics(isolated,background,isolated,background,policy='occluded')['status']=='FAIL'
    assert visibility_metrics(background,background,background,background)['status']=='UNVERIFIED'


def test_bridge_failure_or_timing_drift_cannot_be_cached(tmp_path,monkeypatch):
    config=B.prepare(scene())[1]
    (tmp_path/'timings.json').write_text('{"lines":[{"start":0.6,"end":1.6}]}')
    trace={'flatCamera':{'turns':[{},{}]},'timelineDuration':2,'duration':2.6,
           'sequences':[{'steps':[{'name':'speakCues','start':.6,'speech':1}]}]}
    import aethercartoon.probe as P
    monkeypatch.setattr(P,'probe_composition',lambda *a,**k:trace)
    B.verify_install(tmp_path,config,'synthetic')
    trace['sequences'][0]['steps'][0]['start']=.7
    with pytest.raises(AetherError,match='TIMING_CHANGED'):B.verify_install(tmp_path,config,'synthetic')
    trace['timelineDuration']=3
    with pytest.raises(AetherError,match='EXTENDS'):B.verify_install(tmp_path,config,'synthetic')
    trace['flatCamera']=None
    with pytest.raises(AetherError,match='NOT_EXECUTED'):B.verify_install(tmp_path,config,'synthetic')
