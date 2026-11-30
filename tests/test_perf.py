"""A7: stage instrumentation records what it measures and never changes behaviour or outputs."""
import json
import sys
import time

import pytest

from aethercartoon import perf as perf_mod
from aethercartoon.config import AetherError
from aethercartoon.pipeline import renderer_phases
from aethercartoon.util import run

CHILD = r"""
import sys, time
print("   30fps . looks (CRF 16) . auto workers (4 cores usable)")
print("   GPU: software")
for code in ["compile", "compile", "capture", "capture", "encode"]:
    print('@hf-progress {"code":"%s","pct":1}' % code, flush=True)
    print("  ###---  25%%  Capturing frame 1/9 (3 workers)")
    time.sleep(0.15)
print("done")
sys.exit(int(sys.argv[1]))
"""


def test_stage_records_wall_cpu_memory_nesting_and_errors(tmp_path, monkeypatch):
    p = perf_mod.Perf()
    with p.stage("outer", scene="s1") as rec:
        rec["cached"] = False
        with p.stage("inner"):
            t = time.perf_counter()
            while time.perf_counter() - t < 0.05:
                pass
    with pytest.raises(ValueError):
        with p.stage("broken"):
            raise ValueError("x")
    inner, outer, broken = p.events
    assert inner["stage"] == "inner" and inner["parent"] == "outer" and inner["wall_s"] >= 0.05 and inner["cpu_s"] > 0
    assert outer["scene"] == "s1" and outer["cached"] is False and outer["wall_s"] >= inner["wall_s"] and "parent" not in outer
    assert broken["error"] == "ValueError"
    for e in p.events:
        assert e["peak_rss_mb"] is not None and e["peak_rss_mb"] >= e["rss_mb"] > 0
        assert (e["children_cpu_s"] is None) == (sys.platform == "win32")
    p.write(tmp_path / "perf.json")
    doc = json.loads((tmp_path / "perf.json").read_text(encoding="utf-8"))
    assert doc["schema"] == 1 and [e["stage"] for e in doc["events"]] == ["inner", "outer", "broken"]

    target = tmp_path / "env.jsonl"
    monkeypatch.setenv("AETHER_PERF", str(target))
    p.flush_env()
    rows = [json.loads(x) for x in target.read_text(encoding="utf-8").splitlines()]
    assert [r["stage"] for r in rows] == ["inner", "outer", "broken"] and all("pid" in r for r in rows)


def test_null_recorder_is_inert():
    with perf_mod.NULL.stage("x", a=1) as rec:
        rec["b"] = 2
    assert perf_mod.NULL.events == []


@pytest.mark.parametrize("code", [0, 3])
def test_run_phase_capture_keeps_log_bytes_and_tail(tmp_path, code):
    """The opt-in reader must produce exactly the log and tail of the default path, plus phase timestamps."""
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    results = {}
    for mode in ("plain", "phases"):
        log = tmp_path / f"{mode}.log"
        phases = [] if mode == "phases" else None
        try:
            out = run([sys.executable, script, code], log=log, what="child", phases=phases)
            results[mode] = ("ok", out.stdout, phases)
        except AetherError as e:
            results[mode] = ("err", str(e).replace(str(tmp_path / mode), "<log>"), phases)
        body = log.read_text(encoding="utf-8").split("\n", 2)[2]          # drop the command/timing header
        results[mode] += (body,)
    assert results["plain"][0] == results["phases"][0] == ("ok" if code == 0 else "err")
    assert results["plain"][1] == results["phases"][1] and results["plain"][3] == results["phases"][3]
    phases = results["phases"][2]
    assert [p["code"] for p in phases if "code" in p] == ["compile", "capture", "encode"]   # changes only
    notes = [p["note"] for p in phases if "note" in p]
    assert any("workers" in n for n in notes) and any("GPU" in n for n in notes) and not any("%" in n for n in notes)
    assert [p["workers"] for p in phases if "workers" in p] == [3]
    ts = [p["t"] for p in phases if "code" in p]
    assert ts == sorted(ts) and ts[1] - ts[0] >= 0.25


def test_renderer_phase_spans():
    ph = [{"note": "GPU: software", "t": 0.0}, {"code": "compile", "t": 10.0}, {"code": "capture", "t": 12.5},
          {"code": "encode", "t": 40.0}, {"code": "capture", "t": 41.0}]
    r = renderer_phases(ph, t_end=50.0)
    assert r == {"phase_s": {"compile": 2.5, "capture": 36.5, "encode": 1.0}, "notes": ["GPU: software"], "workers": None}
    assert renderer_phases([{"workers": 4, "t": 1.0}], t_end=1.0) == {"phase_s": {}, "notes": [], "workers": 4}


def test_render_workers_follow_hyperframes_rule_and_available_memory():
    from aethercartoon import renderer
    from aethercartoon.perf import available_mb

    hd, w = (1920, 1080), renderer.render_workers
    assert w(741, hd, 64000, cpus=24) == 6                       # HyperFrames' auto ceiling on 24 cores
    assert w(741, hd, 4434, cpus=24) == 2                        # baseline laptop memory: (4434 - 1024 - 1200) // 800
    assert w(741, hd, 5000, cpus=24) == 3
    assert w(741, hd, 3900, cpus=24) == 2 and w(741, hd, 3524, cpus=24) == 1   # 1 worker below 3824 MB under the old 1400 MB rule
    assert w(741, hd, 3000, cpus=24) == 1                        # 2 workers need 1024 + 1200 + 2 * 800 = 3824 MB
    assert w(741, hd, 900, cpus=24) == 1                         # memory wins over the 2-worker floor
    assert w(100, hd, 64000, cpus=24) == 3 and w(59, hd, 64000, cpus=24) == 1 and w(130, hd, 64000, cpus=4) == 2
    assert w(741, (1280, 720), 4434, cpus=24) == 6               # smaller canvas, smaller browsers: (4434-1024-533)//356 = 8 -> HF max 6
    assert w(741, (1280, 720), 2500, cpus=24) == 2
    assert w(741, hd, None, cpus=24) == 6                        # memory unknown: HyperFrames' rule only
    assert w(741, hd, 4434, "3") == 3 and w(741, hd, 4434, "auto") is None
    with pytest.raises(AetherError):
        w(741, hd, 4434, "0")
    a = available_mb()
    assert a is not None and a > 0


def test_no_worker_oversubscription():
    """A7 checklist: capture workers never exceed cores-2 (HyperFrames' rule), its safe max of 6, the 16-worker hard cap
    or the memory available; tiny or memory-starved renders get one; an explicit override is still capped at 16."""
    from aethercartoon import renderer

    hd, w = (1920, 1080), renderer.render_workers
    for cpus in (1, 2, 3, 4, 8, 24, 128):
        for frames in (1, 59, 60, 119, 120, 600, 5000):
            for avail in (None, 500, 2600, 3824, 8000, 64000):
                n = w(frames, hd, avail, cpus=cpus)
                assert 1 <= n <= renderer.HF_SAFE_MAX, (cpus, frames, avail, n)
                assert n == 1 or n <= max(1, cpus - 2) or (frames >= 120 and n == 2), (cpus, frames, avail, n)
                cap = renderer.memory_cap(hd, avail)
                assert cap is None or n <= cap, (cpus, frames, avail, n, cap)
    assert w(5000, hd, 64000, "999") == renderer.MAX_WORKERS
