"""A7 benchmark harness: reproducible cold/warm production and verification measurements.

    # Windows: run from a shell where `. .\\scripts\\env.ps1` was sourced (same environment as aether.ps1)
    python scripts/bench/bench.py produce examples/films/a-day-out.screenplay.json --label base-1min --repeats 3
    python scripts/bench/bench.py verify  <generation dir> --label verify-5min --repeats 3
    python scripts/bench/bench.py summary reports/a7/bench/base-1min [more dirs]

`produce`: each repeat uses FRESH cache/build/output roots (cold: every stage misses), then re-runs the same command
on those roots (warm: every stage hits; assemble + verify + publish remain). Same screenplay, same flags.

Measured from outside (psutil, every --interval s) over the whole process tree (Python, Node, Chrome, FFmpeg):
  wall, tree CPU (sum over every process seen of its last observed user+system time; a process living less than one
  interval is missed), peak tree RSS (sum of resident sets at one instant), process count, system CPU busy % and
  minimum available RAM during the run (background-load indicators). Inside: the engine's stage events
  ($AETHER_PERF, aethercartoon/perf.py) give stage boundaries; tree peak RSS and CPU are attributed to stages by time.
Correctness of each run: exit code, verification status and film SHA-256 (compared across repeats).

Results: <root>/<label>/run-<i>-<cold|warm>.json and summary.json / summary.md (median and min-max of 3 repeats).
Do not compare numbers across machines or with background load that differs (recorded per run).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
MB = 2 ** 20


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def du(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def _cmd_out(cmd: list) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
    except Exception:
        return None


def machine() -> dict:
    cpu = platform.processor()
    if os.name == "nt":
        try:
            import winreg

            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    elif Path("/proc/cpuinfo").is_file():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    vm = psutil.virtual_memory()
    git = _cmd_out(["git", "-C", str(ROOT), "rev-parse", "HEAD"])
    dirty = bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip())
    lock = json.loads((ROOT / "aether.lock.json").read_text(encoding="utf-8"))
    return {"cpu": cpu, "cores_physical": psutil.cpu_count(logical=False), "cores_logical": psutil.cpu_count(), "ram_total_gb": round(vm.total / 2**30, 2),
            "os": platform.platform(), "python": sys.version.split()[0], "node": _cmd_out(["node", "--version"]),
            "ffmpeg": _cmd_out(["ffmpeg", "-version"]), "hyperframes_cli": lock.get("hyperframes_cli"), "git": git, "git_dirty": dirty}


class Sampler(threading.Thread):
    def __init__(self, root_pid: int, interval: float):
        super().__init__(daemon=True)
        self.root = psutil.Process(root_pid)
        self.interval = interval
        self.samples: list[tuple[float, float, float, int]] = []    # (t, tree_rss_mb, cum_tree_cpu_s, nprocs)
        self.cpu_last: dict[tuple[int, float], float] = {}           # (pid, create_time) -> last user+system
        self.max_procs = 0
        self.min_avail_mb = psutil.virtual_memory().available / MB
        self.stop = threading.Event()

    def _procs(self) -> list:
        try:
            return [self.root, *self.root.children(recursive=True)]
        except psutil.Error:
            return []

    def run(self) -> None:
        psutil.cpu_percent(None)
        while True:
            rss, n = 0, 0
            for p in self._procs():
                try:
                    with p.oneshot():
                        rss += p.memory_info().rss
                        ct = p.cpu_times()
                        self.cpu_last[(p.pid, p.create_time())] = ct.user + ct.system
                    n += 1
                except psutil.Error:
                    continue
            self.max_procs = max(self.max_procs, n)
            self.min_avail_mb = min(self.min_avail_mb, psutil.virtual_memory().available / MB)
            self.samples.append((time.time(), rss / MB, sum(self.cpu_last.values()), n))
            if self.stop.wait(self.interval):
                break
        self.system_cpu_pct = psutil.cpu_percent(None)


def _cpu_at(samples, t: float) -> float:
    prev = samples[0]
    for s in samples:
        if s[0] > t:
            if s[0] == prev[0]:
                return s[2]
            return prev[2] + (s[2] - prev[2]) * (t - prev[0]) / (s[0] - prev[0])
        prev = s
    return samples[-1][2]


def attribute(events: list[dict], samples: list) -> list[dict]:
    out = []
    for e in events:
        a, b = e["t0"], e["t0"] + e["wall_s"]
        win = [s for s in samples if a <= s[0] <= b]
        peak = max((s[1] for s in win), default=None)          # None: the stage was shorter than one sampling interval
        out.append({**e, "tree_peak_rss_mb": None if peak is None else round(peak, 1),
                    "tree_cpu_s": round(_cpu_at(samples, b) - _cpu_at(samples, a), 2) if samples else None})
    return out


def run_one(cmd: list, env: dict, interval: float, perf_file: Path, log_file: Path) -> dict:
    if perf_file.exists():
        perf_file.unlink()
    env = {**env, "AETHER_PERF": str(perf_file)}
    t0 = time.time()
    w0 = time.perf_counter()
    with open(log_file, "wb") as log:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        sm = Sampler(proc.pid, interval)
        sm.start()
        code = proc.wait()
        wall = time.perf_counter() - w0
        sm.stop.set()
        sm.join()
    events = [json.loads(x) for x in perf_file.read_text(encoding="utf-8").splitlines()] if perf_file.exists() else []
    s = sm.samples
    top = sum(e["wall_s"] for e in events if "parent" not in e and "thread" not in e and not e["stage"].startswith("verify."))
    return {"unattributed_s": round(wall - top, 2) if events else None,"cmd": [str(c) for c in cmd], "exit": code, "t0": round(t0, 3), "wall_s": round(wall, 2),
            "tree_cpu_s": round(s[-1][2], 2) if s else None, "tree_peak_rss_mb": round(max(x[1] for x in s), 1) if s else None,
            "max_procs": sm.max_procs, "samples": len(s), "interval_s": interval,
            "system_cpu_busy_pct": getattr(sm, "system_cpu_pct", None), "min_available_ram_mb": round(sm.min_avail_mb),
            "python_peak_rss_mb": max((e.get("peak_rss_mb") or 0 for e in events), default=None),
            "stages": attribute(events, s)}


def _env(extra: list[str]) -> dict:
    env = dict(os.environ)
    for kv in extra:
        k, _, v = kv.partition("=")
        env[k] = v
    if os.name == "nt" and "compat" not in env.get("PYTHONPATH", ""):
        sys.exit("bench: source scripts\\env.ps1 first (the same environment aether.ps1 uses)")
    return env


def _generation(out_root: Path, film_id: str) -> Path | None:
    ptr = out_root / film_id / "CURRENT.json"
    if ptr.is_file():
        rec = json.loads(ptr.read_text(encoding="utf-8"))
        return out_root / film_id / rec.get("generation", "")
    gens = sorted((out_root / film_id).glob("*/*/manifest.json"), key=lambda p: p.stat().st_mtime)
    return gens[-1].parent if gens else None


def cmd_produce(a) -> None:
    fixture = Path(a.screenplay).resolve()
    film_id = json.loads(fixture.read_text(encoding="utf-8"))["id"]
    dest = Path(a.root) / a.label
    dest.mkdir(parents=True, exist_ok=True)
    a.flags = [] if a.online else ["--offline"]
    meta = {"label": a.label, "kind": "produce", "fixture": str(fixture.relative_to(ROOT)) if fixture.is_relative_to(ROOT) else str(fixture),
            "fixture_sha256": sha256(fixture), "flags": a.flags, "env_overrides": a.env, "machine": machine(), "repeats": a.repeats}
    (dest / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    base_env = _env(a.env)
    for i in range(1, a.repeats + 1):
        work = Path(a.work) / a.label / f"r{i}"
        if work.exists():
            shutil.rmtree(work)
        roots = {"AETHER_CACHE": work / "cache", "AETHER_BUILD": work / "build", "AETHER_OUTPUT": work / "out"}
        env = {**base_env, **{k: str(v) for k, v in roots.items()}}
        cmd = [sys.executable, "-m", "aethercartoon", "produce", str(fixture), *a.flags]
        for mode in ("cold", "warm")[: 2 if a.warm else 1]:
            avail = psutil.virtual_memory().available / MB
            print(f"[{a.label}] repeat {i} {mode} ... (available RAM {avail:.0f} MB)", flush=True)
            r = run_one(cmd, env, a.interval, dest / f"run-{i}-{mode}.perf.jsonl", dest / f"run-{i}-{mode}.log")
            gen = _generation(roots["AETHER_OUTPUT"], film_id)
            r.update(repeat=i, mode=mode, available_ram_mb_at_start=round(avail), generation=str(gen) if gen else None,
                     disk_mb={k[7:].lower(): round(du(v) / MB, 1) for k, v in roots.items()})
            if gen and (gen / "film.mp4").is_file():
                vr = json.loads((gen / "verify.json").read_text(encoding="utf-8")) if (gen / "verify.json").is_file() else {}
                r.update(film_sha256=sha256(gen / "film.mp4"), verify_status=vr.get("status"), generation_mb=round(du(gen) / MB, 1),
                         film_mb=round((gen / "film.mp4").stat().st_size / MB, 2),
                         film_duration_s=json.loads((gen / "manifest.json").read_text(encoding="utf-8"))["output"]["duration"],
                         audio_mix_margin_db=(vr.get("checks", {}).get("audio_mix", {}) or {}).get("worst_margin_db"))
            (dest / f"run-{i}-{mode}.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
            print(f"    exit {r['exit']}  wall {r['wall_s']:.1f}s  tree cpu {r['tree_cpu_s']}s  peak tree rss {r['tree_peak_rss_mb']} MB  "
                  f"verify {r.get('verify_status')}  film {str(r.get('film_sha256'))[:12]}", flush=True)
        if not a.keep and i < a.repeats:
            shutil.rmtree(work, ignore_errors=True)
    summarize([dest])


def cmd_verify(a) -> None:
    gen = Path(a.generation).resolve()
    dest = Path(a.root) / a.label
    dest.mkdir(parents=True, exist_ok=True)
    mf = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
    meta = {"label": a.label, "kind": "verify", "generation": str(gen), "film_sha256": sha256(gen / mf["output"]["path"]),
            "film_duration_s": mf["output"]["duration"], "machine": machine(), "repeats": a.repeats, "env_overrides": a.env}
    (dest / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    env = _env(a.env)
    for i in range(1, a.repeats + 1):
        avail = psutil.virtual_memory().available / MB
        print(f"[{a.label}] verify repeat {i} (available RAM {avail:.0f} MB)", flush=True)
        r = run_one([sys.executable, "-m", "aethercartoon", "verify", str(gen), "--json"], env, a.interval,
                    dest / f"run-{i}-verify.perf.jsonl", dest / f"run-{i}-verify.log")
        try:
            rep = json.loads((dest / f"run-{i}-verify.log").read_text(encoding="utf-8"))
            r.update(verify_status=rep.get("status"), audio_mix_margin_db=rep["checks"].get("audio_mix", {}).get("worst_margin_db"))
        except (ValueError, KeyError):
            r["verify_status"] = None
        r.update(repeat=i, mode="verify", available_ram_mb_at_start=round(avail))
        (dest / f"run-{i}-verify.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        print(f"    exit {r['exit']}  wall {r['wall_s']:.1f}s  tree cpu {r['tree_cpu_s']}s  peak tree rss {r['tree_peak_rss_mb']} MB  "
              f"python peak {r['python_peak_rss_mb']} MB  verify {r.get('verify_status')}", flush=True)
    summarize([dest])


def _stat(xs: list) -> dict | None:
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"median": round(statistics.median(xs), 2), "min": round(min(xs), 2), "max": round(max(xs), 2), "n": len(xs)}


def summarize(dirs: list[Path]) -> None:
    for d in dirs:
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("run-*-*.json")) if not p.name.endswith(".perf.jsonl")]
        out = {"meta": meta, "modes": {}}
        md = [f"# {meta['label']} ({meta['kind']})", "", f"machine: {meta['machine']['cpu']}, {meta['machine']['cores_physical']}C/"
              f"{meta['machine']['cores_logical']}T, {meta['machine']['ram_total_gb']} GB; git {str(meta['machine']['git'])[:10]}"
              f"{' (dirty)' if meta['machine']['git_dirty'] else ''}", ""]
        for mode in ("cold", "warm", "verify"):
            rs = [r for r in runs if r["mode"] == mode]
            if not rs:
                continue
            stages: dict[str, list] = {}
            for r in rs:
                per: dict[str, dict] = {}
                for e in r["stages"]:
                    k = e["stage"]
                    agg = per.setdefault(k, {"wall_s": 0.0, "tree_cpu_s": 0.0, "tree_peak_rss_mb": None, "py_peak": 0.0, "phases": {}, "workers": None})
                    agg["wall_s"] += e["wall_s"]
                    agg["tree_cpu_s"] += e.get("tree_cpu_s") or 0.0
                    if e.get("tree_peak_rss_mb") is not None:
                        agg["tree_peak_rss_mb"] = max(agg["tree_peak_rss_mb"] or 0.0, e["tree_peak_rss_mb"])
                    if (e.get("renderer") or {}).get("workers"):
                        agg["workers"] = max(agg["workers"] or 0, e["renderer"]["workers"])
                    agg["py_peak"] = max(agg["py_peak"], e.get("peak_rss_mb") or 0.0)
                    for ph, sec in ((e.get("renderer") or {}).get("phase_s") or {}).items():
                        agg["phases"][ph] = agg["phases"].get(ph, 0.0) + sec
                for k, v in per.items():
                    stages.setdefault(k, []).append(v)
            m = {"runs": len(rs), "exit_codes": sorted({r["exit"] for r in rs}), "verify": sorted({str(r.get("verify_status")) for r in rs}),
                 "film_sha256_distinct": len({r.get("film_sha256") for r in rs if r.get("film_sha256")}),
                 "wall_s": _stat([r["wall_s"] for r in rs]), "unattributed_s": _stat([r.get("unattributed_s") for r in rs]), "tree_cpu_s": _stat([r["tree_cpu_s"] for r in rs]),
                 "tree_peak_rss_mb": _stat([r["tree_peak_rss_mb"] for r in rs]), "python_peak_rss_mb": _stat([r["python_peak_rss_mb"] for r in rs]),
                 "max_procs": _stat([r["max_procs"] for r in rs]), "available_ram_mb_at_start": _stat([r["available_ram_mb_at_start"] for r in rs]),
                 "min_available_ram_mb": _stat([r["min_available_ram_mb"] for r in rs]), "system_cpu_busy_pct": _stat([r.get("system_cpu_busy_pct") for r in rs]),
                 "audio_mix_margin_db": _stat([r.get("audio_mix_margin_db") for r in rs]),
                 "disk_mb": {k: _stat([r.get("disk_mb", {}).get(k) for r in rs]) for k in ("cache", "build", "output")} if rs[0].get("disk_mb") else None,
                 "stages": {k: {"wall_s": _stat([x["wall_s"] for x in v]), "tree_cpu_s": _stat([x["tree_cpu_s"] for x in v]),
                                "tree_peak_rss_mb": _stat([x["tree_peak_rss_mb"] for x in v]), "python_peak_rss_mb": _stat([x["py_peak"] for x in v]),
                                "workers_max": _stat([x["workers"] for x in v]),
                                **({"phases_s": {ph: _stat([x["phases"].get(ph) for x in v]) for ph in sorted({p for x in v for p in x["phases"]})}}
                                   if any(x["phases"] for x in v) else {})}
                            for k, v in stages.items()}}
            out["modes"][mode] = m
            f = lambda s: "-" if not s else f"{s['median']} [{s['min']}-{s['max']}]"
            md += [f"## {mode} (n={m['runs']}; exit {m['exit_codes']}; verify {m['verify']}; distinct films {m['film_sha256_distinct']})", "",
                   "| metric | median [min-max] |", "|---|---|",
                   *(f"| {k} | {f(m[k])} |" for k in ("wall_s", "unattributed_s", "tree_cpu_s", "tree_peak_rss_mb", "python_peak_rss_mb", "max_procs",
                                                      "available_ram_mb_at_start", "min_available_ram_mb", "system_cpu_busy_pct", "audio_mix_margin_db")),
                   "", "| stage (summed over scenes) | wall s | tree CPU s | tree peak RSS MB | python peak RSS MB |", "|---|---|---|---|---|",
                   *(f"| {k} | {f(v['wall_s'])} | {f(v['tree_cpu_s'])} | {f(v['tree_peak_rss_mb'])} | {f(v['python_peak_rss_mb'])} |"
                     for k, v in m["stages"].items()), ""]
            for k, v in m["stages"].items():
                if v.get("phases_s"):
                    md += [f"{k} phases: " + ", ".join(f"{ph} {f(s)}" for ph, s in v["phases_s"].items())
                           + (f"; capture workers (max per scene) {f(v['workers_max'])}" if v.get("workers_max") else ""), ""]
        (d / "summary.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        (d / "summary.md").write_text("\n".join(md), encoding="utf-8")
        print("\n".join(md))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--label", required=True)
    common.add_argument("--repeats", type=int, default=3)
    common.add_argument("--root", default=str(ROOT / "reports" / "a7" / "bench"))
    common.add_argument("--interval", type=float, default=0.1)
    common.add_argument("--env", action="append", default=[], help="K=V passed to the engine (experiments)")
    p = sub.add_parser("produce", parents=[common])
    p.add_argument("screenplay")
    p.add_argument("--work", default=str(ROOT / "reports" / "a7" / "work"))
    p.add_argument("--no-warm", dest="warm", action="store_false")
    p.add_argument("--keep", action="store_true", help="keep every repeat's cache/output (default: keep only the last)")
    p.add_argument("--online", action="store_true", help="omit --offline (default: offline production, as qualified)")
    p.set_defaults(fn=cmd_produce)
    v = sub.add_parser("verify", parents=[common])
    v.add_argument("generation")
    v.set_defaults(fn=cmd_verify)
    s = sub.add_parser("summary")
    s.add_argument("dirs", nargs="+")
    s.set_defaults(fn=lambda a: summarize([Path(d) for d in a.dirs]))
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
