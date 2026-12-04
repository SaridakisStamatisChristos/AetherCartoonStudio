"""Counterfactual raster visibility for native flat stages, not semantic recognition.

A subject's isolated silhouette is measured against the unchanged background.
Its contribution in the full scene is measured by hiding just that subject. This
detects actual opaque occluders which DOM bounding boxes alone cannot detect.
"""
from __future__ import annotations

import json
import base64
import html
import importlib.util
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .config import AetherError
from .project_schema import canonical,sha
from .project_store import write_new


def decode_png(png: bytes, width: int, height: int) -> np.ndarray:
    result=subprocess.run(['ffmpeg','-v','error','-i','pipe:0','-vf',f'scale={width}:{height}:flags=lanczos',
                           '-f','rawvideo','-pix_fmt','gray','pipe:1'],input=png,capture_output=True,timeout=30)
    if result.returncode or len(result.stdout)!=width*height:raise AetherError('SHOT_REFERENCE_PNG_DECODE_FAILED')
    return np.frombuffer(result.stdout,np.uint8).reshape(height,width)


def visibility_metrics(full, without, isolated, background, *, policy='visible') -> dict:
    if any(a.shape!=full.shape or a.ndim!=2 or not np.isfinite(a).all() for a in (full,without,isolated,background)):
        raise AetherError('SHOT_VISIBILITY_PIXEL_SHAPE')
    if policy not in ('visible','occluded'):raise AetherError('SHOT_VISIBILITY_POLICY')
    mask=np.abs(isolated.astype(float)-background.astype(float))>12
    count=int(mask.sum())
    contribution=np.abs(full.astype(float)-without.astype(float))>12
    fraction=float((contribution & mask).sum()/count) if count else 0
    # This gate measures raster contribution, not identity, pose or semantics.
    # A nearly uniform/background-matched subject has no usable silhouette oracle.
    good=fraction>=.9 if policy=='visible' else fraction<=.1
    return {'status':'UNVERIFIED' if count<32 else 'PASS' if good else 'FAIL',
            'policy':policy,'isolated_mask_pixels':count,'visible_fraction':round(fraction,5),
            'limits':{'pixel_delta_min':12,'mask_pixels_min':32,'visible_min':.9,'occluded_max':.1}}


def capture_visibility(page, actor: str, bounds: list[int], reference, *, policy='visible') -> dict:
    height,width=reference.shape;x,y,w,h=bounds;name=json.dumps(actor)
    # Native flat visual layers are direct clips. Hide their visibility only;
    # layout, timeline state and all sampled geometry remain unchanged.
    page.evaluate('window.__visSaved=Array.from(document.querySelector("[data-composition-id]").children).filter(e=>e.classList.contains("clip")&&e.tagName!=="AUDIO").map(e=>[e,e.style.cssText]);void 0;')
    def capture():return decode_png(page.capture(),width,height)[y:y+h,x:x+w]
    try:
        page.evaluate('document.getElementById('+name+').style.setProperty("visibility","hidden","important");void 0;')
        without=capture()
        page.evaluate('__visSaved.forEach(([e,s])=>{e.style.cssText=s;if(!["wall","floor",'+name+'].includes(e.id))e.style.setProperty("visibility","hidden","important")});void 0;')
        isolated=capture()
        page.evaluate('document.getElementById('+name+').style.setProperty("visibility","hidden","important");void 0;')
        background=capture()
    finally:
        page.evaluate('__visSaved.forEach(([e,s])=>e.style.cssText=s);delete window.__visSaved;void 0;')
    full=reference[y:y+h,x:x+w]
    positive=visibility_metrics(full,without,isolated,background,policy=policy)
    # Opaque cover and removed cover controls share the independently captured
    # native silhouette. They do not generate or qualify another film.
    negative=visibility_metrics(without,without,isolated,background,policy='visible')
    if policy=='occluded':negative=visibility_metrics(isolated,background,isolated,background,policy='occluded')
    return {'actor':actor,'bounds':bounds,**positive,'negative_control':negative}


def native_visibility(plan, geometry, comp: Path, destination: Path, settings, *, cover_control=False) -> dict:
    """Capture real native raster/opaque-cover controls without encoding a film.

    This is separately labeled from decoded-film qualification. Cover controls
    mutate only this disposable browser page; no source or evidence file changes.
    """
    if geometry['status']!='PASS' or geometry['plan_sha256']!=sha(canonical(plan)):
        raise AetherError('SHOT_GEOMETRY_NOT_QUALIFIED')
    from .cast_catalog import load_catalog
    from .shot_context import inspect_composition
    ctx=inspect_composition(comp,plan['source_context']['fps'],load_catalog(settings),chrome=settings.chrome())
    if ctx['composition_sha256']!=geometry['composition_sha256'] or ctx.get('mode')!='flat':
        raise AetherError('SHOT_REFERENCE_COMPOSITION_CHANGED')
    spec=importlib.util.spec_from_file_location('aether_visibility_chrome',settings.require_char_root()/'tools/chrome_run.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    samples={s['frame']:s for s in geometry['samples']}
    frames=sorted({min(samples,key=lambda f:abs(f-(s['start_frame']+s['end_frame']-1)//2)) for s in plan['shots']})
    if len(frames)>32:raise AetherError('SHOT_VISIBILITY_REFERENCE_BUDGET')
    width,height=ctx['canvas'];checks=[];controls=[];images=[]
    with tempfile.TemporaryDirectory(prefix='aether-visibility-') as tmp:
        work=Path(tmp)/'comp';shutil.copytree(comp,work)
        with module.Page45((work/'index.html').as_uri(),settings.chrome(),size=(width,height),
                           wait_js='window.__timelines && window.__timelines['+json.dumps(ctx['scene_id'])+']') as page:
            page.call('Network.enable');page.call('Network.setBlockedURLs',{'urls':['http://*','https://*']})
            page.evaluate('gsap.ticker.sleep();window.__visibilityTL=window.__timelines['+json.dumps(ctx['scene_id'])+'];__visibilityTL.pause();void 0;')
            for f in frames:
                t=f/ctx['fps']
                page.evaluate('__visibilityTL.totalTime(.000001,false);__visibilityTL.totalTime('+str(t)+',false);void 0;')
                png=page.capture();reference=decode_png(png,width,height)
                images.append('<figure><img width="480" src="data:image/png;base64,'+base64.b64encode(png).decode('ascii')+'"><figcaption>Native frame '+str(f)+' — '+html.escape(samples[f]['shot'])+'</figcaption></figure>')
                for row in samples[f]['required']:
                    x,y,w,h=row['bounds'];x0,y0=int(np.floor(x)),int(np.floor(y))
                    bounds=[x0,y0,int(np.ceil(x+w))-x0,int(np.ceil(y+h))-y0]
                    if min(x0,y0)<0 or x0+bounds[2]>width or y0+bounds[3]>height:raise AetherError('SHOT_VISIBILITY_OUTSIDE_CANVAS')
                    checks.append({'frame':f,**capture_visibility(page,row['actor'],bounds,reference,policy=row.get('visibility','visible'))})
                    if cover_control:
                        # A real opaque raster occluder, wholly inside disposable scratch.
                        page.evaluate('var cover=document.createElement("div");cover.id="c6-cover-control";cover.className="clip";cover.style.cssText="position:absolute;inset:0;background:#111;z-index:9999";document.querySelector("[data-composition-id]").appendChild(cover);void 0;')
                        try:
                            covered=decode_png(page.capture(),width,height)
                            failed=capture_visibility(page,row['actor'],bounds,covered)
                            accepted=capture_visibility(page,row['actor'],bounds,covered,policy='occluded')
                            controls.append({'frame':f,'actor':row['actor'],'visible_policy':failed['status'],
                                             'explicit_occluded_policy':accepted['status'],'visible_fraction':failed['visible_fraction']})
                        finally:page.evaluate('document.getElementById("c6-cover-control").remove();void 0;')
    status='PASS' if checks and all(c['status']=='PASS' and c['negative_control']['status']=='FAIL' for c in checks) else 'FAIL' if any(c['status']=='FAIL' for c in checks) else 'UNVERIFIED'
    if any(c['visible_policy']!='FAIL' or c['explicit_occluded_policy']!='PASS' for c in controls):status='FAIL'
    receipt={'schema_version':1,'status':status,'basis':'actual native browser raster counterfactuals; no encoded film',
             'composition_sha256':ctx['composition_sha256'],'plan_sha256':sha(canonical(plan)),
             'checks':checks,'opaque_cover_controls':controls,'encoded_film_status':'UNVERIFIED','editorial_status':'UNVERIFIED',
             'limits':['Raster contribution is not semantic silhouette recognition or editorial acceptance',
                       'Native flat direct clip layers only; world occlusion is not covered by this oracle']}
    destination.mkdir(parents=False,exist_ok=False)
    write_new(destination/'visibility.json',canonical(receipt,8*1024*1024))
    write_new(destination/'contact.html',('<!doctype html><meta charset="utf-8"><title>Native visibility</title><p>Native raster '+status+'; encoded film UNVERIFIED; editorial UNVERIFIED.</p>'+''.join(images)).encode())
    return receipt
