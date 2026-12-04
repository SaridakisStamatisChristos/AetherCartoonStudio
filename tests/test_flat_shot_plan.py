"""Flat camera lowering preserves authored story and uses existing native fields."""
import copy
from types import SimpleNamespace

import pytest

from aethercartoon.config import AetherError
from aethercartoon.flat_shot_plan import lower_flat
from aethercartoon.project_schema import canonical,sha


def inputs():
    doc={'id':'flat','scenes':[{'id':'one','characters':['mia','kai'],
          'script':[{'who':'mia','say':'Hello.','do':['wave']},{'who':'kai','say':'I am listening.'}]}]}
    lib={'mia':{'rig':'vet','voice':'af_heart','height':600},'kai':{'rig':'vet','voice':'am_puck','height':600}}
    req={'schema_version':1,'scene_id':'one','document_sha256':sha(canonical(doc)),
         'library_sha256':sha(canonical(lib)),'shots':[{'id':'close','turn_index':0,'intent':'close_up','subjects':['mia'],'rationale':'Show the greeting.'},
             {'id':'listen','turn_index':1,'intent':'reaction','subjects':['mia'],'rationale':'Hold on the listening friend.'}]}
    return doc,lib,req


def run(doc,lib,req):
    return lower_flat(SimpleNamespace(sha256='a'*64,commit='b'*40),doc,lib,req)


def test_lowering_is_deterministic_and_preserves_every_story_field():
    doc,lib,req=inputs();before=copy.deepcopy((doc,lib,req));r=run(doc,lib,req)
    assert r==run(doc,lib,req) and r['status']=='PENDING_COMPILE'
    assert (doc,lib,req)==before
    scene=r['document']['scenes'][0]
    assert scene['camera']=={'kind':'face'}
    assert scene['script'][0]['shot']=='face' and scene['script'][1]['shot']==['mia']
    for old,new in zip(doc['scenes'][0]['script'],scene['script']):
        assert old=={k:v for k,v in new.items() if k!='shot'}


@pytest.mark.parametrize('intent,native',[('medium','chest'),('full','full'),('wide','wide'),('establishing','wide'),('static',False)])
def test_exact_native_primitive_mapping(intent,native):
    doc,lib,req=inputs();req['shots'][0]['intent']=intent
    assert run(doc,lib,req)['document']['scenes'][0]['script'][0]['shot']==native


def test_native_pair_faces_and_unsupported_geometry_are_explicit():
    doc,lib,req=inputs();row=req['shots'][0];row.update(intent='two_shot',subjects=['mia','kai'])
    assert run(doc,lib,req)['document']['scenes'][0]['script'][0]['shot']==['mia','kai']
    for intent in ('insert','over_shoulder','tracking'):
        row['intent']=intent;r=run(doc,lib,req)
        assert r['status']=='MISSING_CAPABILITY' and r['missing']


def test_explicit_native_cut_options_survive_and_unsafe_options_fail_closed():
    doc,lib,req=inputs();doc['scenes'][0]['camera']={'duration':0,'lead':.25}
    req['document_sha256']=sha(canonical(doc))
    assert run(doc,lib,req)['document']['scenes'][0]['camera']=={'duration':0,'lead':.25,'kind':'face'}
    for value in ({'duration':True},{'duration':-1},{'code':'unsafe'},{'fill':2}):
        doc['scenes'][0]['camera']=value;req['document_sha256']=sha(canonical(doc))
        with pytest.raises(AetherError):run(doc,lib,req)


def test_stale_source_unknown_target_or_duplicate_address_rejected():
    for kind in ('source','library','target','duplicate','unsafe'):
        doc,lib,req=inputs()
        if kind=='source':doc['scenes'][0]['script'][0]['say']='Changed.'
        elif kind=='library':lib['mia']['voice']='af_bella'
        elif kind=='target':req['shots'][0]['subjects']=['missing']
        elif kind=='duplicate':req['shots'][1]['turn_index']=0
        else:req['shots'][0]['code']='run something'
        with pytest.raises(AetherError):run(doc,lib,req)


def test_static_native_false_is_explicit_and_true_or_numbers_still_reject():
    from aethercartoon import screenplay
    doc,lib,req=inputs()
    for row in req['shots']:row['intent']='static'
    r=run(doc,lib,req)
    assert r['document']['scenes'][0]['camera'] is False
    assert all(t['shot'] is False for t in r['document']['scenes'][0]['script'])
    for value in (True,0,1,None):
        invalid=copy.deepcopy(r['document']);invalid['scenes'][0]['script'][0]['shot']=value
        with pytest.raises(AetherError):screenplay.parse(invalid,None,library=lib)


def test_foundry_uses_studio_bridge_without_changing_authored_story():
    from test_foundry_adoption import pin
    doc,lib,req=inputs()
    lib['mia']['foundry']=pin();lib['mia'].pop('rig')
    req['library_sha256']=sha(canonical(lib))
    result=run(doc,lib,req)
    assert result['status']=='PENDING_COMPILE'
    from aethercartoon.flat_camera import prepare, identity
    from aethercartoon.screenplay import parse
    scene=parse(result['document'],None,library=lib).scenes[0].upstream
    native,config=prepare(scene)
    assert all('shot' not in t for t in native['script'])
    assert config['turns']==[{'who':'mia','shot':'face'},{'who':'kai','shot':['mia']}]
    assert identity(config)['config_sha256']==sha(canonical(config))
    assert scene['script'][0]['shot']=='face'
