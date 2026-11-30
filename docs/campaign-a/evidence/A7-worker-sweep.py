"""Render one compiled scene with different worker counts (software capture); sample the process tree.

Measures wall, phases, tree CPU, peak tree RSS, RSS per Chrome renderer, and the decoded-frame md5 of the output
(must be identical for every worker count). Safety: kills the render if available RAM drops below GUARD_MB.

usage (from a shell with scripts\\env.ps1 sourced):
  python docs/campaign-a/evidence/A7-worker-sweep.py COMPOSITION_DIR OUT_DIR 3 5 7
"""
import hashlib
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from aethercartoon import renderer
from aethercartoon.config import Settings

GUARD_MB = 1000


def framemd5(p):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:v", "-f", "framemd5", "-"], capture_output=True, text=True, check=True).stdout
    return hashlib.sha256(out.encode()).hexdigest()[:12]


def run(comp: Path, out: Path, workers: int) -> dict:
    s = Settings()
    work = out / f"w{workers}"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(comp, work / "comp", ignore=shutil.ignore_patterns("*.stamp.json", ".aether*"))
    env = renderer.render_env(s, s.env(), work / "hfcache")
    mp4 = work / "out.mp4"
    cmd = [*renderer.command(s), "render", "--fps", "30", "--quality", "looks", "--workers", str(workers), "-o", str(mp4), "."]
    t0 = time.perf_counter()
    log = open(work / "render.log", "wb")
    proc = subprocess.Popen(cmd, cwd=work / "comp", env=env, stdout=log, stderr=subprocess.STDOUT)
    root = psutil.Process(proc.pid)
    peak = cpu_seen = 0.0
    min_avail = 1e9
    per_proc_peak = {}
    killed = None
    cpu = {}
    while proc.poll() is None:
        try:
            procs = [root, *root.children(recursive=True)]
        except psutil.Error:
            break
        rss = 0
        for p in procs:
            try:
                with p.oneshot():
                    m = p.memory_info().rss
                    c = p.cpu_times()
                    rss += m
                    cpu[p.pid] = c.user + c.system
                    key = p.name() + (" renderer" if "--type=renderer" in " ".join(p.cmdline()) else "")
                    per_proc_peak[key] = max(per_proc_peak.get(key, 0), m)
            except psutil.Error:
                pass
        peak = max(peak, rss)
        avail = psutil.virtual_memory().available / 2**20
        min_avail = min(min_avail, avail)
        if avail < GUARD_MB:
            killed = f"available RAM {avail:.0f} MB < {GUARD_MB}"
            for p in reversed(procs):
                try:
                    p.kill()
                except psutil.Error:
                    pass
            break
        time.sleep(0.2)
    proc.wait()
    log.close()
    wall = time.perf_counter() - t0
    text = (work / "render.log").read_text(encoding="utf-8", errors="replace")
    summary = next((ln.strip() for ln in text.splitlines() if "screenshot capture" in ln or "beginframe" in ln.lower() and "capture" in ln), "")
    res = {"workers": workers, "exit": proc.returncode, "killed": killed, "wall_s": round(wall, 1), "tree_cpu_s": round(sum(cpu.values()), 1),
           "peak_tree_rss_mb": round(peak / 2**20), "min_available_mb": round(min_avail),
           "peak_rss_by_kind_mb": {k: round(v / 2**20) for k, v in sorted(per_proc_peak.items(), key=lambda kv: -kv[1])[:6]},
           "hf_summary": summary, "frames_md5": framemd5(mp4) if mp4.exists() and not killed else None}
    print(json.dumps(res), flush=True)
    return res


if __name__ == "__main__":
    comp, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = [run(comp, out, int(w)) for w in sys.argv[3:]]
    (out / "sweep.json").write_text(json.dumps(results, indent=1))
