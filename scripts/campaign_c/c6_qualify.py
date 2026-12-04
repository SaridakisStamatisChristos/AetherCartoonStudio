"""C6 native-world qualification using a preserved C5 source generation.

Default: actual local compile/probe only. --render: one real two-scene CPU film,
normal A verification, fresh C6 geometry/pixel checks and real contact sheets.
No creative provider; no edits to dependencies or the source generation.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from aethercartoon.config import Settings, AetherError
from aethercartoon.cast_catalog import load_catalog
from aethercartoon.pipeline import Producer
from aethercartoon import screenplay
from aethercartoon.project_schema import canonical, sha
from aethercartoon.project_store import write_new
from aethercartoon.shot_context import inspect_composition
from aethercartoon.shot_plan import make_plan, sample_frames
from aethercartoon.shot_verify import check_geometry
from aethercartoon.shot_media import check_media
from aethercartoon.probe import probe_composition
from aethercartoon.util import sha256_file


class ObservedProducer(Producer):
    """Record actual compiler outputs; never infer cache identity from filenames."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.compositions={}

    def _compile(self,scene,*args,**kwargs):
        result=super()._compile(scene,*args,**kwargs)
        self.compositions[scene.id]=result[0]
        return result


def request(context,index):
    n=context['frames']
    ranges=([(0,12,'pan'),(12,148,'wide'),(148,196,'zoom_out'),(196,n,'wide')]
            if index==0 else [(0,n,'wide')])
    rows=[]
    for i,(start,end,intent) in enumerate(ranges):
        rows.append({'id':f'shot-{i+1}','start_frame':start,'end_frame':end,'intent':intent,
                     'subjects':['amira','river','fern'],'offscreen':[],'region':'action','lighting':'day',
                     'transition':{'kind':'cut','frames':0},'easing':'native' if intent in ('pan','zoom_out') else 'none',
                     'axis_side':1,'screen_direction':1,
                     'rationale':'Establish the friends before speech; keep gestures and the pet visible; hold during critical dialogue.'})
    return {'schema_version':1,'scene_id':context['scene_id'],'canvas':context['canvas'],
            'fps':context['fps'],'seed':7,'shots':rows}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('source_generation',type=Path)
    ap.add_argument('destination',type=Path)
    ap.add_argument('--ace-root',type=Path,required=True)
    ap.add_argument('--cache',type=Path,required=True)
    ap.add_argument('--render',action='store_true')
    args=ap.parse_args()
    work=args.destination.absolute();work.mkdir(parents=False,exist_ok=False)
    source=args.source_generation
    doc=json.loads((source/'screenplay.json').read_text(encoding='utf-8'))
    library=json.loads((source/'library.json').read_text(encoding='utf-8'))['characters']
    # Native 1080p canvas, preserving native world framing and all C5 identities,
    # text, voices, placements, costumes and actions. No output-only upscale.
    doc['id']='c6-native-shots';doc['canvas']={'width':1920,'height':1080}
    settings=Settings(offline=True,char_root=args.ace_root,cache_dir=args.cache,
                      build_dir=work/'build',output_dir=work/'outputs')
    catalog=load_catalog(settings)
    write_new(work/'source-screenplay.json',canonical(doc))
    def parse(value):
        return screenplay.parse(value,settings,source=work/'source-screenplay.json',library=library)
    base=ObservedProducer(settings,dry_run=True)
    base.produce(parse(doc),work/'unused')
    plans=[]
    for i,sc in enumerate(doc['scenes']):
        comp=base.compositions[sc['id']]
        ctx=inspect_composition(comp,24,catalog,chrome=settings.chrome())
        authored=request(ctx,i)
        planned=make_plan(catalog,authored,ctx)
        if planned['status']!='PENDING_GEOMETRY':
            raise AetherError('C6_PLAN_NOT_EXECUTABLE')
        plans.append(planned)
        write_new(work/(sc['id']+'-request.json'),canonical(authored))
        write_new(work/(sc['id']+'-plan.json'),canonical(planned))
        if planned['cameraTrack']:
            sc['cameraTrack']=planned['cameraTrack']
    write_new(work/'screenplay.json',canonical(doc))
    final=ObservedProducer(settings,dry_run=True)
    final.produce(parse(doc),work/'unused')
    reports=[]
    for sc,planned in zip(doc['scenes'],plans):
        comp=final.compositions[sc['id']]
        ctx=inspect_composition(comp,24,catalog,chrome=settings.chrome())
        trace=probe_composition(comp,[f/24 for f in sample_frames(planned)],chrome=settings.chrome(),framing=True)
        checked=check_geometry(planned,ctx,trace)
        write_new(work/(sc['id']+'-geometry.json'),canonical(checked,32*1024*1024))
        if checked['status']!='PASS':
            print(json.dumps(checked['findings'][:5]),flush=True)
            raise AetherError('C6_GEOMETRY_FAIL')
        reports.append(checked)
        print(sc['id'],'geometry PASS',checked['checked_subject_samples'],'subject samples',flush=True)
    summary={'schema_version':1,'studio_parent':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
             'ace_revision':catalog.commit,'catalog_sha256':catalog.sha256,'geometry':'PASS','rendered_films':0,
             'media_status':'UNVERIFIED','editorial_status':'UNVERIFIED','creative_provider_calls':0}
    if args.render:
        result=Producer(settings).produce(parse(doc),work/'film')
        generation=work/'film'/result['published']['generation']
        summary.update({'rendered_films':1,'media_status':result['verification']['status'],
                        'publication_state':result['published']['state'],'film_sha256':sha256_file(generation/'film.mp4'),
                        'manifest_sha256':sha256_file(generation/'manifest.json'),
                        'verify_sha256':sha256_file(generation/'verify.json'),
                        'a_checks':{k:v['status'] for k,v in result['verification']['checks'].items()}})
        write_new(work/'c6-production.json',canonical(summary))
        for sc,p,g in zip(doc['scenes'],plans,reports):
            media=check_media(p,g,generation,work/(sc['id']+'-preview'),settings)
            summary.setdefault('c6_pixels',{})[sc['id']]={'status':media['status'],'subject_samples':len(media['checks']),
                'failed_samples':sum(c['status']=='FAIL' for c in media['checks']),
                'rejected_shift_controls':sum(c['status']=='FAIL' for c in media['negative_controls'])}
            print(sc['id'],'pixels',summary['c6_pixels'][sc['id']],flush=True)
    write_new(work/'c6-evidence.json',canonical(summary))
    print(json.dumps(summary,indent=2),flush=True)
    if args.render and (summary['media_status']!='PASS' or any(r['status']!='PASS' for r in summary.get('c6_pixels',{}).values())):
        raise AetherError('C6_MEDIA_NOT_QUALIFIED')


if __name__=='__main__':
    main()
