"""Real FFmpeg parts, independent frame/sample oracle; no cartoon acceptance film."""
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import subprocess

import pytest

from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer
from aethercartoon import srt


@pytest.mark.parametrize("blend",[0.01,0.4,0.5])
def test_fractional_frame_fade_uses_one_schedule_for_audio_video_and_subtitles(tmp_path,blend):
    settings=Settings(cache_dir=tmp_path/"cache",build_dir=tmp_path/"build",output_dir=tmp_path/"out")
    parts=[]
    for i,frames in enumerate((27,30)):
        path=tmp_path/f"part-{i}.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color=c=red:s=64x64:r=24:d={frames/24}",
                        "-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t",str(frames/24),
                        "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(path)],
                       capture_output=True,check=True,timeout=30)
        parts.append(SimpleNamespace(id=f"scene-{i}",part=path,part_key=str(i)*64,duration=frames/24,
              timings={"duration":1.1 if i==0 else 1.25,"lines":[{"start":0.1,"end":0.25,"text":f"Line {i}"}]},
              speech=[{"who":"speaker"}]))
    producer=Producer(settings)
    producer.prov=SimpleNamespace(ffmpeg_inputs=lambda:{"synthetic_test":"real FFmpeg parts"})
    plan=SimpleNamespace(transition="fade",transition_duration=blend,fps=24,width=64,height=64,subtitles=True,poster=None)
    candidate=tmp_path/"candidate";candidate.mkdir()
    logs=tmp_path/"logs";logs.mkdir()
    result=producer._assemble(plan,parts,candidate,logs)
    # Independent integer arithmetic: 0.4*24=9.6 -> ten frames. The original
    # 0.4-second audio fade made the second subtitle 16.667 ms late.
    blend_frames=round(Fraction(str(blend))*24)
    offset=Fraction(27-blend_frames,24)
    expected=[(0.1,0.25,"Line 0"),(float(offset+Fraction(1,10)),float(offset+Fraction(1,4)),"Line 1")]
    assert srt.compare(candidate/"film.srt",expected,result["duration"])["status"]=="PASS"
    assert result["scene_offsets"]==[0,round(float(offset),3)]
    assert result["probe"]["video"]["frames"]==57-blend_frames
