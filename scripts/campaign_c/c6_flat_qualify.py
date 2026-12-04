"""Frozen C6 flat fixture corpus; real pinned compiler, native raster and optional film.

No provider, dependency mutation or threshold exception. Source is a preserved C5/C6
generation's identities and speech, copied into new confined scratch. A failed gate
is retained and stops the run, rather than selecting a different passing fixture.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import subprocess
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from aethercartoon.config import Settings,AetherError
from aethercartoon.cast_catalog import load_catalog
from aethercartoon.flat_shot_plan import lower_flat
from aethercartoon.flat_shot_context import inspect_flat,visibility_plan
from aethercartoon.project_schema import canonical,sha
from aethercartoon.project_store import write_new
from aethercartoon.screenplay import parse
from aethercartoon.probe import probe_composition
from aethercartoon.shot_plan import sample_frames
from aethercartoon.shot_verify import check_geometry
from aethercartoon.shot_visibility import native_visibility
from aethercartoon.shot_media import check_media
from aethercartoon.pipeline import Producer
from aethercartoon.util import sha256_file
from scripts.campaign_c.c6_qualify import ObservedProducer

GREETING='Hello, Fern. Shall we explore the garden?'
REPLY='Fern found the path. Let us follow together.'


def fixtures(library):
    base={'captions':True,'background':{'wall':'#bed5b4','floor':'#a8b99a'},
          'characters':[{'name':'amira','x':960}],
          'script':[{'who':'amira','say':GREETING,'do':['wave']}]}
    solo=dict(copy.deepcopy(base),id='close-captions')
    group={'id':'group-pet','captions':False,'background':base['background'],
           'characters':[{'name':'amira','x':500},{'name':'river','x':1400},{'name':'fern','x':960}],
           'script':[{'who':'river','say':REPLY,'do':['wave']},
                     {'who':'fern','do':[['express','happy',1]]}]}
    moving=copy.deepcopy(base);moving.update(id='moving-speaker',captions=False)
    moving['script'][0]['do']=[['walk',2,60],'wave']
    reaction=copy.deepcopy(group);reaction.update(id='offscreen-reaction',captions=False)
    reaction['camera']={'duration':0,'lead':.25}
    # Explicit native reaction during Amira's line, with the listener framed.
    reaction['script']=[{'who':'amira','say':GREETING},{'who':'river','do':['wave']}]
    narrator=copy.deepcopy(group);narrator.update(id='narrator-set',captions=False)
    narrator['characters'].append('voiceover')
    narrator['script']=[{'who':'voiceover','say':GREETING},{'who':'fern','do':[['express','happy',1]]}]
    portrait=copy.deepcopy(base);portrait.update(id='vertical-short',captions=False)
    portrait['characters'][0]['x']=540
    pair=copy.deepcopy(group);pair.update(id='two-shot-dialogue',captions=True)
    pair['characters']=pair['characters'][:2]
    pair['script']=[{'who':'amira','say':GREETING,'do':['wave']},
                    {'who':'river','say':REPLY,'do':['wave']}]
    cases=[(solo,['close_up'],['amira'],'face',1920,1080),
           (group,['static']*2,['amira','river','fern'],'action',1920,1080),
           (moving,['wide'],['amira'],'action',1920,1080),
           (reaction,['reaction','static'],['river'],'face',1920,1080),
           (narrator,['static']*2,['amira','river','fern'],'action',1920,1080),
           (portrait,['close_up'],['amira'],'face',1080,1920),
           (pair,['two_shot']*2,['amira','river'],'face',1920,1080)]
    return cases


def negative_controls(plan,ctx,trace):
    """Corrupt actual measured traces, with expectations independent of solver output."""
    results=[]
    mid=len(trace['samples'])//2
    shot=next(s for s in plan['shots'] if s['start_frame']<=round(trace['samples'][mid]['t']*ctx['fps'])<s['end_frame'])
    who=shot['subjects'][0];region=shot['region']
    for kind in ('clipping','hidden','caption_overlap','time','aspect','coverage'):
        bad=copy.deepcopy(trace);sample=bad['samples'][mid]
        actor=next(a for a in sample['framing'] if a['host']==who)
        if kind=='clipping':actor['regions'][region][0]=-100
        elif kind=='hidden':actor['visible']=False
        elif kind=='caption_overlap':sample['caption']={'visible':True,'box':actor['regions'][region]}
        elif kind=='time':sample['t']+=1/ctx['fps']
        elif kind=='aspect':bad['width']+=1
        else:bad['samples'].pop(mid)
        try:
            report=check_geometry(plan,ctx,bad)
            rejected=report['status']=='FAIL'
            codes=sorted({f['code'] for f in report['findings']})
        except AetherError as exc:
            rejected=True;codes=[str(exc).split(':')[0]]
        if not rejected:raise AetherError('C6_NEGATIVE_CONTROL_ACCEPTED: '+kind)
        results.append({'control':kind,'outcome':'REJECTED','diagnostics':codes})
    for kind in ('wrong_target','zero_duration'):
        bad=copy.deepcopy(plan['request'])
        if kind=='wrong_target':bad['shots'][0]['subjects']=['not_in_the_cast']
        else:bad['shots'][0]['end_frame']=bad['shots'][0]['start_frame']
        try:visibility_plan(bad,ctx)
        except AetherError:results.append({'control':kind,'outcome':'REJECTED'})
        else:raise AetherError('C6_NEGATIVE_CONTROL_ACCEPTED: '+kind)
    if len(shot['subjects'])>=2:
        bad=copy.deepcopy(trace);a,b=[next(a for a in bad['samples'][mid]['framing'] if a['host']==n) for n in shot['subjects'][:2]]
        a['regions'][region][0],b['regions'][region][0]=b['regions'][region][0],a['regions'][region][0]
        warned=any(w['code']=='MEASURED_SCREEN_ORDER_FLIP' for w in check_geometry(plan,ctx,bad)['warnings'])
        if not warned:raise AetherError('C6_DIRECTION_FLIP_NOT_WARNED')
        results.append({'control':'screen_order_flip','outcome':'WARNED'})
    return results


def main():
    ap=argparse.ArgumentParser();ap.add_argument('source_generation',type=Path);ap.add_argument('destination',type=Path)
    ap.add_argument('--ace-root',type=Path,required=True);ap.add_argument('--cache',type=Path,required=True)
    ap.add_argument('--render',action='store_true')
    ap.add_argument('--only',nargs='+',help='run named corpus fixtures only; omitted cases remain unqualified by this run')
    ap.add_argument('--build-root',type=Path,help='reuse previously validated content-addressed compiler objects')
    args=ap.parse_args()
    work=args.destination.absolute();work.mkdir(parents=False,exist_ok=False)
    library=json.loads((args.source_generation/'library.json').read_text(encoding='utf-8'))['characters']
    library['voiceover']={'narrator':True,'voice':'af_heart','speed':1,'lang':'en-us'}
    settings=Settings(offline=True,char_root=args.ace_root,cache_dir=args.cache,build_dir=args.build_root or work/'build')
    catalog=load_catalog(settings);cases=fixtures(library);records=[];documents=[];plans=[];geometries=[]
    if args.only:
        if not set(args.only)<={c[0]['id'] for c in cases}:raise AetherError('C6_UNKNOWN_FIXTURE')
        cases=[c for c in cases if c[0]['id'] in args.only]
    if args.render and [c[0]['id'] for c in cases[:2]]!=['close-captions','group-pet']:
        raise AetherError('C6_RENDER_REQUIRES_FROZEN_FILM_FIXTURES')
    write_new(work/'library.json',canonical({'characters':library}))
    for scene,intents,subjects,region,width,height in cases:
        sid=scene['id'];document={'id':'c6-'+sid,'canvas':{'width':width,'height':height},
             'output':{'width':width,'height':height,'fps':24,'quality':'standard','lipsync':'rhubarb'},'scenes':[scene]}
        shots=[]
        for i,(turn,intent) in enumerate(zip(scene['script'],intents)):
            target=['river'] if intent=='reaction' else subjects if intent in ('static','two_shot') else [turn['who']]
            shots.append({'id':'shot-'+str(i+1),'turn_index':i,'intent':intent,'subjects':target,
                          'rationale':'Frozen C6 fixture: '+sid+'; use native framing without substitutions.'})
        request={'schema_version':1,'scene_id':sid,'document_sha256':sha(canonical(document)),
                 'library_sha256':sha(canonical(library)),'shots':shots}
        proposal=lower_flat(catalog,document,library,request)
        write_new(work/(sid+'-proposal.json'),canonical(proposal))
        if proposal['status']!='PENDING_COMPILE':raise AetherError('C6_FLAT_FIXTURE_UNSUPPORTED: '+sid)
        document=proposal['document'];documents.append(document)
        producer=ObservedProducer(settings,dry_run=True)
        producer.produce(parse(document,settings,library=library),work/'unused')
        comp=producer.compositions[sid];ctx=inspect_flat(comp,24,catalog,chrome=settings.chrome())
        req={'schema_version':1,**{k:ctx[k] for k in ('scene_id','canvas','fps','composition_sha256')},
             'shots':[{'id':'visible','start_frame':0,'end_frame':ctx['frames'],'subjects':subjects,
                       'offscreen':[],'region':region,'rationale':'Frozen native framing and visibility fixture: '+sid}]}
        if sid=='offscreen-reaction':
            # Native lead-in/pan and final wide return remain visible parts of
            # the plan; only the held reaction asserts intentional offscreen.
            shot=ctx['native_shots'][0];back=ctx['native_shots'][-1]
            first=math.ceil((shot['start']+shot['duration'])*24)
            last=math.ceil((back['start']+back['duration'])*24)
            req['shots']=[dict(req['shots'][0],id='opening',end_frame=first,subjects=['amira','river']),
                          dict(req['shots'][0],id='reaction',start_frame=first,end_frame=last,offscreen=['amira']),
                          dict(req['shots'][0],id='return',start_frame=last,subjects=['amira','river'])]
        plan=visibility_plan(req,ctx);plans.append(plan)
        trace=probe_composition(comp,[f/24 for f in sample_frames(plan)],chrome=settings.chrome(),framing=True)
        geometry=check_geometry(plan,ctx,trace);geometries.append(geometry)
        write_new(work/(sid+'-plan.json'),canonical(plan));write_new(work/(sid+'-trace.json'),canonical(trace,32*1024*1024))
        write_new(work/(sid+'-geometry.json'),canonical(geometry,32*1024*1024))
        print(sid,'geometry',geometry['status'],geometry['checked_subject_samples'],geometry['findings'][:2],flush=True)
        if geometry['status']!='PASS':raise AetherError('C6_FLAT_GEOMETRY_FAIL: '+sid)
        controls=negative_controls(plan,ctx,trace)
        raster=native_visibility(plan,geometry,comp,work/(sid+'-raster'),settings,cover_control=sid in ('close-captions','group-pet'))
        records.append({'fixture':sid,'document_sha256':proposal['document_sha256'],'plan_sha256':sha(canonical(plan)),
                        'trace_sha256':sha(canonical(trace,32*1024*1024)),
                        'composition_sha256':ctx['composition_sha256'],'geometry':geometry['status'],
                        'subject_samples':geometry['checked_subject_samples'],'native_raster':raster['status'],
                        'geometry_negative_controls':controls,
                        'raster_checks':len(raster['checks']),'opaque_controls':raster['opaque_cover_controls'],
                        'native_shots':ctx['native_shots']})
        write_new(work/(sid+'-summary.json'),canonical(records[-1]))
        print(sid,'raster',raster['status'],flush=True)
        if raster['status']!='PASS':raise AetherError('C6_FLAT_RASTER_FAIL: '+sid)
    summary={'schema_version':1,'studio_parent':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
             'ace_revision':catalog.commit,'catalog_sha256':catalog.sha256,'fixtures':records,'fresh_films':0,
             'creative_provider_calls':0,'editorial_status':'UNVERIFIED'}
    if args.render:
        doc=copy.deepcopy(documents[0]);doc['id']='c6-flat-film';doc['scenes'].append(copy.deepcopy(documents[1]['scenes'][0]))
        doc['transition']={'kind':'cut','duration':0}
        write_new(work/'film-screenplay.json',canonical(doc))
        result=Producer(settings).produce(parse(doc,settings,library=library,source=work/'film-screenplay.json'),work/'film')
        gen=work/'film'/result['published']['generation']
        summary.update(fresh_films=1,media_status=result['verification']['status'],publication_state=result['published']['state'],
                       film_sha256=sha256_file(gen/'film.mp4'),manifest_sha256=sha256_file(gen/'manifest.json'),
                       verify_sha256=sha256_file(gen/'verify.json'),a_checks={k:v['status'] for k,v in result['verification']['checks'].items()})
        write_new(work/'production.json',canonical(summary))
        pixels=[]
        for plan,geometry in zip(plans[:2],geometries[:2]):
            pixels.append(check_media(plan,geometry,gen,work/(plan['source_context']['scene_id']+'-film-preview'),settings))
        summary['film_pixels']=[{'scene':p['source_context']['scene_id'],'status':r['status'],'patches':len(r['checks']),
                                 'visibility':len(r['visibility']),'rejected_shift_controls':sum(c['status']=='FAIL' for c in r['negative_controls'])}
                                for p,r in zip(plans,pixels)]
    write_new(work/'summary.json',canonical(summary,8*1024*1024));print(json.dumps(summary,indent=2),flush=True)
    if args.render and (summary['media_status']!='PASS' or any(r['status']!='PASS' for r in summary['film_pixels'])):
        raise AetherError('C6_FLAT_MEDIA_NOT_QUALIFIED')


if __name__=='__main__':main()
