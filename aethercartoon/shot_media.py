"""C6 real-frame contact sheet and independently captured raster references."""
from __future__ import annotations

import base64
import html
import importlib.util
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

import numpy as np

from . import avvisual, expect
from .config import AetherError
from .project_schema import canonical, sha
from .project_store import read_limited, write_new
from .shot_verify import compare_pixels
from .util import sha256_file


def png_gray(array: np.ndarray) -> bytes:
    def chunk(kind, raw):
        return struct.pack('>I',len(raw))+kind+raw+struct.pack('>I',zlib.crc32(kind+raw)&0xffffffff)
    h,w=array.shape
    raw=b''.join(b'\0'+row.tobytes() for row in array.astype(np.uint8))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,0,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')


def check_media(plan, geometry, generation: Path, destination: Path, settings) -> dict:
    if geometry['status'] != 'PASS' or geometry['plan_sha256'] != sha(canonical(plan)):
        raise AetherError('SHOT_GEOMETRY_NOT_QUALIFIED')
    generation, destination = Path(generation), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise AetherError('SHOT_PREVIEW_DESTINATION_EXISTS')
    manifest=json.loads(read_limited(generation/'manifest.json',8*1024*1024))
    film=generation/'film.mp4'
    if sha256_file(film) != manifest['output']['sha256']:
        raise AetherError('SHOT_FILM_DIGEST_MISMATCH')
    exp=expect.build(generation,manifest)
    scene=next((s for s in exp.scenes if s.id==plan['source_context']['scene_id']),None)
    if scene is None or scene.frames!=plan['source_context']['frames'] or exp.fps!=plan['source_context']['fps']:
        raise AetherError('SHOT_FILM_TIMELINE_MISMATCH')
    from .cast_catalog import load_catalog
    from .shot_context import inspect_composition
    # Re-open current compiled bytes; a changed file between trace and capture
    # cannot borrow the old geometry result.
    context=inspect_composition(scene.evidence,exp.fps,load_catalog(settings),chrome=settings.chrome())
    if context['composition_sha256']!=geometry['composition_sha256']:
        raise AetherError('SHOT_REFERENCE_COMPOSITION_CHANGED')
    samples={s['frame']:s for s in geometry['samples']}
    selected={min(samples),max(samples)}
    for row in plan['shots']:
        selected.update((row['start_frame'],row['end_frame']-1,(row['start_frame']+row['end_frame']-1)//2))
    if len(selected)>32:
        raise AetherError('SHOT_PIXEL_REFERENCE_BUDGET: at most 32 distinct reference frames per check')
    # Use the already instrumented sample nearest each shot midpoint; boundaries
    # are always exact. Blend frames are explicitly excluded from pixel matching.
    selected={min(samples,key=lambda k:abs(k-f)) for f in selected}
    excluded=[f for f in selected if any(a<=scene.offset_frames+f<b for a,b in exp.blend_windows())]
    selected=sorted(selected-set(excluded))
    sx,sy=exp.width/exp.canvas[0],exp.height/exp.canvas[1]
    requests,boxes={},{}
    for f in selected:
        requests[scene.offset_frames+f]=[(0,0,exp.width,exp.height)]
        boxes[f]=[]
        for region in samples[f]['required']:
            x,y,w,h=region['bounds'];x0,y0=math.floor(x*sx),math.floor(y*sy)
            box=(x0,y0,math.ceil((x+w)*sx)-x0,math.ceil((y+h)*sy)-y0)
            if box[0]<0 or box[1]<0 or box[0]+box[2]>exp.width or box[1]+box[3]>exp.height:
                raise AetherError('SHOT_PIXEL_REGION_OUTSIDE_FILM')
            boxes[f].append((region['actor'],box))
    if len(selected)*exp.width*exp.height>128*1024*1024:
        raise AetherError('SHOT_PREVIEW_MEMORY_BUDGET')
    actual=avvisual.grab_crops(film,requests,exp.width,exp.height)
    root=settings.require_char_root()
    if subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()!=settings.char_commit_pinned:
        raise AetherError('SHOT_REFERENCE_ACE_PIN_MISMATCH')
    spec=importlib.util.spec_from_file_location('aether_pinned_chrome_run',root/'tools/chrome_run.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    checks,images,negative_controls,visibility=[],[],[],[]
    with tempfile.TemporaryDirectory(prefix='aether-shot-reference-') as tmp:
        work=Path(tmp)/'comp';shutil.copytree(scene.evidence,work)
        with module.Page45((work/'index.html').as_uri(),settings.chrome(),size=tuple(exp.canvas),
                           wait_js='window.__timelines && window.__timelines['+json.dumps(scene.id)+']') as page:
            page.call('Network.enable');page.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
            page.evaluate('gsap.ticker.sleep();window.__shotTL=window.__timelines['+json.dumps(scene.id)+'];__shotTL.pause();void 0;')
            for f in selected:
                prime='__shotTL.totalTime(.000001,false);' if f==0 else ''
                page.evaluate(prime+'__shotTL.totalTime('+str(f/exp.fps)+',false);document.querySelectorAll(".clip[data-start]").forEach(e=>{const t='+str(f/exp.fps)+';e.style.visibility=t>=+e.dataset.start&&t<+e.dataset.start+(+e.dataset.duration||Infinity)?"":"hidden"});void 0;')
                png=page.capture()
                result=subprocess.run(['ffmpeg','-v','error','-i','pipe:0','-vf',f'scale={exp.width}:{exp.height}:flags=lanczos',
                                       '-f','rawvideo','-pix_fmt','gray','pipe:1'],input=png,capture_output=True,timeout=30)
                if result.returncode or len(result.stdout)!=exp.width*exp.height:
                    raise AetherError('SHOT_REFERENCE_PNG_DECODE_FAILED')
                reference=np.frombuffer(result.stdout,np.uint8).reshape(exp.height,exp.width)
                observed=actual[scene.offset_frames+f][0]
                for who,(x,y,w,h) in boxes[f]:
                    metrics=compare_pixels(reference[y:y+h,x:x+w],observed[y:y+h,x:x+w])
                    checks.append({'frame':f,'actor':who,'bounds':[x,y,w,h],**metrics})
                    patch=reference[y:y+h,x:x+w]
                    negative_controls.append({'frame':f,'actor':who,'control':'half-width shifted actual reference pixels',
                                              **compare_pixels(patch,np.roll(patch,max(1,w//2),axis=1))})
                    if context.get('mode')=='flat':
                        from .shot_visibility import capture_visibility
                        policy=next(r.get('visibility','visible') for r in samples[f]['required'] if r['actor']==who)
                        visibility.append({'frame':f,**capture_visibility(page,who,[x,y,w,h],reference,policy=policy)})
                encoded=base64.b64encode(png_gray(observed)).decode('ascii')
                images.append('<figure><img width="480" src="data:image/png;base64,'+encoded+'"><figcaption>Frame '+str(f)+' — '+html.escape(samples[f]['shot'])+'</figcaption></figure>')
    status='PASS' if checks and all(c['status']=='PASS' for c in checks) else 'FAIL' if any(c['status']=='FAIL' for c in checks) else 'UNVERIFIED'
    if status=='PASS' and not any(c['status']=='FAIL' for c in negative_controls):
        status='UNVERIFIED'
    if visibility:
        if any(c['status']=='FAIL' for c in visibility):status='FAIL'
        elif any(c['status']!='PASS' or c['negative_control']['status']!='FAIL' for c in visibility):status='UNVERIFIED'
    receipt={'schema_version':1,'status':status,'basis':'decoded film patches vs independently captured native composition at exact timestamps',
             'film_sha256':manifest['output']['sha256'],'plan_sha256':sha(canonical(plan)),
             'geometry_sha256':sha(canonical(geometry,32*1024*1024)), 'checks':checks,'negative_controls':negative_controls,'visibility':visibility,'blend_frames_excluded':sorted(excluded),
             'editorial_status':'UNVERIFIED','limits':['Reference capture uses local Chrome and pinned ACE helper; software rasterization can differ from HyperFrames',
             '32 reference-frame maximum; intermediate geometry samples are more numerous','Grayscale patch agreement is not a perceptual or semantic guarantee']}
    timeline=''.join('<tr><td>'+html.escape(str(s['id']))+'</td><td>'+str(s['start_frame'])+'–'+str(s['end_frame'])+'</td><td>'+html.escape(s['intent'])+'</td><td>'+html.escape(s['rationale'])+'</td></tr>' for s in plan['shots'])
    body='<!doctype html><meta charset="utf-8"><title>Shot timeline and real frames</title><style>body{font:16px system-ui;margin:2rem;background:#111;color:#eee}table{border-collapse:collapse}td{padding:.5rem;border:1px solid #555}main{display:flex;flex-wrap:wrap}figure{margin:.5rem}</style><h1>Shot timeline and real frames</h1><p>Technical status: '+status+'; independent editorial review: UNVERIFIED.</p><table>'+timeline+'</table><main>'+''.join(images)+'</main>'
    destination.mkdir(parents=False,exist_ok=False)
    write_new(destination/'pixels.json',canonical(receipt,8*1024*1024))
    write_new(destination/'contact.html',body.encode('utf-8'))
    return receipt
