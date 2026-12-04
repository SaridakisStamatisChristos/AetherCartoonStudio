"""Local C6 shot proposals/checks; explicit trusted compiled project input."""
from __future__ import annotations

import json
from pathlib import Path

from .config import AetherError, Settings
from .cast_catalog import load_catalog
from .project_schema import canonical, decode, sha
from .project_store import read_limited, write_new
from .shot_context import inspect_composition
from .shot_plan import make_plan, sample_frames, validate_receipt
from .probe import probe_composition


def register(parser):
    sub=parser.add_subparsers(dest='shot_command',required=True)
    p=sub.add_parser('flat-plan',help='lower flat intent through existing native turn-shot hints (draft only)')
    for name in ('screenplay','library','request','destination'):
        p.add_argument(name,type=Path)
    p.add_argument('--ace-root',type=Path)
    p.set_defaults(fn=execute)
    p=sub.add_parser('flat-visibility',help='bind explicit flat visibility policy to actual compiled timing and camera')
    for name in ('request','composition','destination'):
        p.add_argument(name,type=Path)
    p.add_argument('--ace-root',type=Path)
    p.set_defaults(fn=execute)
    p=sub.add_parser('plan',help='propose native world shots from actual compiled timing')
    p.add_argument('request',type=Path)
    p.add_argument('composition',type=Path)
    p.add_argument('destination',type=Path)
    p.add_argument('--approve-fallback',action='append',default=[],metavar='EXACT_DIGEST',
                   help='explicitly accept one proposed wide fallback; never supplied by model data')
    p.add_argument('--acknowledge-warning',action='append',default=[],metavar='EXACT_DIGEST')
    p.add_argument('--ace-root',type=Path)
    p.set_defaults(fn=execute)
    p=sub.add_parser('check',help='check final compiled camera track and sampled native framing')
    p.add_argument('plan',type=Path)
    p.add_argument('composition',type=Path)
    p.add_argument('destination',type=Path)
    p.add_argument('--expected-sha256',required=True)
    p.add_argument('--ace-root',type=Path)
    p.set_defaults(fn=execute)
    p=sub.add_parser('preview',help='check actual film patches and write timeline/contact HTML')
    for name in ('plan','geometry','generation','destination'):
        p.add_argument(name,type=Path)
    p.add_argument('--expected-sha256',required=True)
    p.add_argument('--ace-root',type=Path)
    p.set_defaults(fn=execute)


def execute(a):
    try:
        settings=Settings(offline=True,**({'char_root':a.ace_root} if a.ace_root else {}))
        catalog=load_catalog(settings)
        if a.shot_command=='flat-plan':
            from .flat_shot_plan import lower_flat
            document=decode(read_limited(a.screenplay,2*1024*1024))
            library=decode(read_limited(a.library,8*1024*1024),8*1024*1024)
            result=lower_flat(catalog,document,library['characters'],decode(read_limited(a.request,2*1024*1024)))
        elif a.shot_command in ('plan','flat-visibility'):
            request=decode(read_limited(a.request,2*1024*1024))
            context=inspect_composition(a.composition,request['fps'],catalog,chrome=settings.chrome())
            if a.shot_command=='flat-visibility':
                from .flat_shot_context import visibility_plan
                result=visibility_plan(request,context)
            else:
                result=make_plan(catalog,request,context,approved_fallbacks=a.approve_fallback,
                                 approved_warnings=a.acknowledge_warning)
        else:
            raw=read_limited(a.plan,8*1024*1024)
            plan=decode(raw,8*1024*1024)
            if sha(canonical(plan,8*1024*1024))!=a.expected_sha256:
                raise AetherError('SHOT_APPROVED_DIGEST_CHANGED')
            if plan['catalog_sha256']!=catalog.sha256:
                raise AetherError('SHOT_CATALOG_STALE')
            validate_receipt(plan,catalog)
            if a.shot_command=='preview':
                from .shot_media import check_media
                geometry=decode(read_limited(a.geometry,32*1024*1024),32*1024*1024)
                result=check_media(plan,geometry,a.generation,a.destination,settings)
            else:
                from .shot_verify import check_geometry
                context=inspect_composition(a.composition,plan['source_context']['fps'],catalog,chrome=settings.chrome())
                trace=probe_composition(a.composition,[f/context['fps'] for f in sample_frames(plan)],
                                        chrome=settings.chrome(),framing=True)
                result=check_geometry(plan,context,trace)
        if a.shot_command!='preview':
            write_new(a.destination,canonical(result,32*1024*1024))
        print(json.dumps({'status':result['status'],'sha256':sha(canonical(result,32*1024*1024)),
                          'editorial_status':'UNVERIFIED'}))
        return 0 if result['status'] in ('PASS','PENDING_GEOMETRY','PENDING_COMPILE') else 1
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise AetherError('shot operation failed: '+type(exc).__name__) from exc
