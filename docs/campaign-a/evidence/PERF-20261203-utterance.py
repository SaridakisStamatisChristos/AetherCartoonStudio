"""Research-only profile; run from the repository root. No production defaults are changed.

python reports/a7/speed20261203/utterance.py --work reports/a7/speed20261203/release-ahead-w2-valid
Fresh work root required. Cold + warm, actual production + verification, 1 GiB free-memory guard.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path.cwd().resolve()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "bench"))
import bench
import psutil
from aethercartoon import screenplay
from aethercartoon.config import Settings
from aethercartoon.pipeline import Producer
from aethercartoon.util import kill_tree, sha256_file


def child() -> None:
    import aethercartoon.pipeline as pipeline
    base_engine = pipeline.SpeechEngine

    class ReleasingEngine(base_engine):
        def speak(self, *args, **kwargs):
            clip = super().speak(*args, **kwargs)
            with self.measure.stage("release_tts") as rec:
                rec["before_rss_mb"] = round(psutil.Process().memory_info().rss / 2**20, 1)
                self._kokoro = None
                self._fresh = False
                gc.collect()
                rec["after_rss_mb"] = round(psutil.Process().memory_info().rss / 2**20, 1)
            return clip

    pipeline.SpeechEngine = ReleasingEngine
    s = Settings(offline=True)
    producer = Producer(s)
    producer.speech.measure = producer.perf
    producer.produce(screenplay.load(ROOT / "examples/films/a-day-out.screenplay.json", s))


def run(work: Path, mode: str) -> dict:
    log_path, perf_path = work / f"{mode}.log", work / f"{mode}.perf.jsonl"
    env = {**os.environ, "AETHER_CACHE": str(work / "cache"), "AETHER_BUILD": str(work / "build"),
           "AETHER_OUTPUT": str(work / "out"), "AETHER_PERF": str(perf_path),
           "AETHER_PREPARE_AHEAD": "1", "AETHER_RENDER_WORKERS": "2", "PRODUCER_BROWSER_GPU_MODE": "software"}
    cmd = [sys.executable, str(Path(__file__).resolve()), "--child"]
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    start = time.perf_counter()
    stopped = None
    with log_path.open("wb") as log:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, **kw)
        sampler = bench.Sampler(proc.pid, 0.1)
        sampler.start()
        try:
            while proc.poll() is None:
                available = psutil.virtual_memory().available / 2**20
                if available < 1024 or time.perf_counter() - start > 1200:
                    stopped = f"free RAM {available:.0f} MB < 1024" if available < 1024 else "20-minute timeout"
                    kill_tree(proc)
                    break
                time.sleep(0.1)
            code = proc.wait(timeout=30)
        finally:
            if proc.poll() is None:
                kill_tree(proc)
            sampler.stop.set()
            sampler.join(timeout=10)
    wall = time.perf_counter() - start
    events = [json.loads(line) for line in perf_path.read_text(encoding="utf-8").splitlines()] if perf_path.exists() else []
    result = {"mode": mode, "exit": code, "guard_stop": stopped, "wall_s": round(wall, 2),
              "min_available_mb": round(sampler.min_avail_mb),
              "tree_peak_rss_mb": round(max(x[1] for x in sampler.samples), 1),
              "tree_cpu_s": round(sampler.samples[-1][2], 2),
              "stages": bench.attribute(events, sampler.samples)}
    pointer = work / "out/a-day-out/CURRENT.json"
    if pointer.exists():
        gen = pointer.parent / json.loads(pointer.read_text(encoding="utf-8"))["generation"]
        manifest = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
        report = json.loads((gen / "verify.json").read_text(encoding="utf-8"))
        result.update(film_sha256=sha256_file(gen / "film.mp4"), verify_status=report["status"],
                      film_duration_s=manifest["output"]["duration"], speech_stats=manifest["speech_stats"],
                      stage_reuse=[sc["reused"] for sc in manifest["scenes"]], generation=str(gen))
    (work / f"{mode}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("stages", "generation")}), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    if args.child:
        child()
    else:
        if args.work is None:
            parser.error("--work is required")
        work = args.work.resolve()
        if not work.is_relative_to(ROOT / "reports/a7"):
            parser.error("--work must be inside reports/a7")
        work.mkdir(parents=True, exist_ok=False)
        meta = {"machine": bench.machine(), "profile_script_sha256": sha256_file(__file__),
                "fixture_sha256": sha256_file(ROOT / "examples/films/a-day-out.screenplay.json"),
                "initial_available_mb": round(psutil.virtual_memory().available / 2**20),
                "settings": {"release_tts_after_utterance": True, "prepare_ahead": True, "render_workers": 2},
                "limits": "n=1; combined profile; compare starting free RAM with baseline; software capture"}
        (work / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        print(json.dumps(meta), flush=True)
        cold = run(work, "cold")
        if cold["exit"] == 0 and cold.get("verify_status") == "PASS":
            run(work, "warm")
