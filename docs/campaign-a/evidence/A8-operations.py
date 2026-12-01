"""A8 operations qualification on a long-form fixture: edits, asset change, interrupt + resume, batch, concurrency.

usage: python A8-operations.py WORK_DIR SCREENPLAY [--seed-cache CACHE_DIR]   (CACHE_DIR/../build/compositions is seeded too)

Every step runs the real CLI (`python -m aethercartoon produce|batch ... --offline`) in a fresh process with isolated
roots under WORK_DIR (AETHER_CACHE / AETHER_BUILD / AETHER_OUTPUT), and is judged from what the engine printed and
published, against expectations written here BEFORE the run (independent of the engine's own verdict):

  base       the fixture plus one background image (SVG, content-hashed asset) on the LAST scene
  warm       identical re-run: no speech synthesized, nothing compiled or rendered, same film bytes
  edit-early one line of the FIRST scene changed: 1 speech, 1 compile, 1 render; other scenes cached
  edit-late  one line of the LAST scene changed: the same, for the last scene
  asset      the background image's bytes changed: 0 speech, 1 compile, 1 render (last scene)
  sound-asset (A8) one sound file's bytes changed: only the scenes whose "sounds" use it are compiled and rendered
  interrupt  a line changed in every scene that has one; the process tree is killed right after the FIRST new render
             finishes. The published generation must be unchanged and every published file still verifies.
  resume     the same command again: the scene rendered before the kill is a cache hit, the rest are rendered,
             the film verifies and is published
  batch      a folder with the edited screenplay and one invalid screenplay: exit 1, the valid one published PASS,
             the invalid one reported, nothing produced for it
  concurrent two different films (different ids, one new line each) at the same time on the shared cache, each
             limited to one capture worker (AETHER_RENDER_WORKERS=1): both exit 0, both PASS, each published
             film is its own (manifest id + per-scene line text), no lock or cache errors

A step's expectation failing is recorded (not raised): the JSON summary lists every check. Free RAM is checked before
each step (>= 1 GB, else the harness stops). Writes only under WORK_DIR.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PY = sys.executable


def free_mb() -> float:
    import psutil
    return psutil.virtual_memory().available / 2**20


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Ops:
    def __init__(self, work: Path, fixture: Path, seed_cache: Path | None):
        self.work = work.resolve()
        self.env = {**os.environ, "AETHER_CACHE": str(self.work / "cache"), "AETHER_BUILD": str(self.work / "build"),
                    "AETHER_OUTPUT": str(self.work / "out"), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        self.src = self.work / "src"
        self.logs = self.work / "logs"
        for d in (self.src, self.logs):
            d.mkdir(parents=True, exist_ok=True)
        if seed_cache and not (self.work / "cache").exists():
            shutil.copytree(seed_cache, self.work / "cache", ignore=shutil.ignore_patterns("locks"))
            comps = seed_cache.parent / "build" / "compositions"         # compiled scenes live in the build root
            if comps.is_dir():
                shutil.copytree(comps, self.work / "build" / "compositions")
        self.base = json.loads(fixture.read_text(encoding="utf-8"))
        self.sfx_dir = fixture.parent / "sfx"                  # A8 fixtures reference sfx/<name>.wav
        if self.sfx_dir.is_dir() and not (self.src / "sfx").exists():
            shutil.copytree(self.sfx_dir, self.src / "sfx")
        self.results: list[dict] = []

    # ----------------------------------------------------------------- inputs
    def write_svg(self, colour: str) -> None:
        (self.src / "bg.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><rect width="1920" height="1080" fill="{colour}"/>'
            f'<circle cx="1500" cy="250" r="140" fill="#ffffffaa"/></svg>\n', encoding="utf-8")

    def screenplay(self, name: str, doc: dict) -> Path:
        p = self.src / f"{name}.screenplay.json"
        p.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        return p

    @staticmethod
    def edit_line(doc: dict, scene: int, suffix: str) -> str:
        for t in doc["scenes"][scene]["script"]:
            if "say" in t:
                t["say"] = t["say"].rstrip(".!?") + f", {suffix}."
                return t["say"]
        raise ValueError(f"scene {scene} has no line")

    # ----------------------------------------------------------------- running
    def run(self, label: str, args: list[str], extra_env: dict | None = None, kill_after_first_render: bool = False) -> dict:
        if free_mb() < 1024:
            raise SystemExit(f"{label}: less than 1 GB free RAM, stopping")
        log = self.logs / f"{label}.log"
        t0 = time.perf_counter()
        env = {**self.env, **(extra_env or {})}
        with open(log, "w", encoding="utf-8") as fh:
            proc = subprocess.Popen([PY, "-m", "aethercartoon", *args], cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            killed = False
            if kill_after_first_render:
                while proc.poll() is None:
                    if re.search(r"render\s+done", log.read_text(encoding="utf-8", errors="replace")):
                        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True) if os.name == "nt" else proc.kill()
                        killed = True
                        break
                    time.sleep(0.5)
            code = proc.wait()
        text = log.read_text(encoding="utf-8", errors="replace")
        return {"label": label, "exit": code, "killed": killed, "seconds": round(time.perf_counter() - t0, 1), "log": text}

    @staticmethod
    def counts(text: str) -> dict:
        return {"speech_new": len(re.findall(r"speech new ", text)), "speech_cached": len(re.findall(r"speech cached ", text)),
                "compile_new": len(re.findall(r"compile done", text)), "compile_cached": len(re.findall(r"compile cached", text)),
                "render_new": len(re.findall(r"render\s+done", text)), "render_cached": len(re.findall(r"render cached", text)),
                "film_cached": bool(re.search(r"^film\s+cached", text, re.M)), "verified_pass": "=> PASS" in text,
                "lock_or_cache_errors": len(re.findall(r"(?i)lock (timeout|error)|corrupt|stale cache|traceback", text))}

    def current(self, film_id: str) -> tuple[str | None, Path | None]:
        ptr = self.work / "out" / film_id / "CURRENT.json"
        if not ptr.is_file():
            return None, None
        g = json.loads(ptr.read_text(encoding="utf-8"))["generation"]
        gen = self.work / "out" / film_id / g                       # the pointer holds "generations/<id>"
        return g, gen

    def verify(self, gen: Path) -> str:
        r = subprocess.run([PY, "-m", "aethercartoon", "verify", str(gen)], cwd=ROOT, env=self.env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return "PASS" if r.returncode == 0 and "=> PASS" in r.stdout else f"FAIL(exit {r.returncode})"

    def check(self, step: str, name: str, ok: bool, observed) -> None:
        self.results.append({"step": step, "check": name, "ok": bool(ok), "observed": observed})
        print(f"  [{'ok' if ok else 'FAIL'}] {step}: {name} -> {observed}", flush=True)

    def expect_counts(self, step: str, r: dict, **want) -> dict:
        c = self.counts(r["log"])
        self.check(step, "exit 0", r["exit"] == 0, r["exit"])
        for k, v in want.items():
            self.check(step, f"{k} == {v}", c[k] == v, c[k])
        self.check(step, "verified PASS", c["verified_pass"], c["verified_pass"])
        self.check(step, "no lock/cache errors", c["lock_or_cache_errors"] == 0, c["lock_or_cache_errors"])
        return c

    # ----------------------------------------------------------------- steps
    def main(self) -> dict:
        fid = self.base["id"]
        n = len(self.base["scenes"])
        last = n - 1
        doc = copy.deepcopy(self.base)
        self.write_svg("#a8c8e8")
        doc["scenes"][last]["background"] = {**doc["scenes"][last].get("background", {}), "image": "bg.svg"}
        sp = self.screenplay(fid, doc)
        prod = lambda p: ["produce", str(p), "--offline"]
        timings = {}

        r = self.run("base", prod(sp)); timings["base"] = r["seconds"]
        self.expect_counts("base", r, compile_new=1, render_new=1)
        g_base, gen = self.current(fid)
        film0 = sha(gen / "film.mp4") if gen else None

        r = self.run("warm", prod(sp)); timings["warm"] = r["seconds"]
        self.expect_counts("warm", r, speech_new=0, compile_new=0, render_new=0)
        _, gen = self.current(fid)
        self.check("warm", "same film bytes", gen is not None and sha(gen / "film.mp4") == film0, None)

        for step, scene in (("edit-early", 0), ("edit-late", last)):
            self.edit_line(doc, scene, "said the narrator's friend" if scene else "of course")
            sp = self.screenplay(fid, doc)
            r = self.run(step, prod(sp)); timings[step] = r["seconds"]
            self.expect_counts(step, r, speech_new=1, compile_new=1, render_new=1, render_cached=n - 1)

        self.write_svg("#e8c8a8")
        r = self.run("asset", prod(sp)); timings["asset"] = r["seconds"]
        self.expect_counts("asset", r, speech_new=0, compile_new=1, render_new=1, render_cached=n - 1)

        # A8: one sound file's bytes change -> exactly the scenes whose "sounds" use that file rebuild
        uses = {}
        for i, sc in enumerate(doc["scenes"]):
            for spec in (sc.get("sounds") or {}).values():
                uses.setdefault(spec if isinstance(spec, str) else spec["file"], set()).add(i)
        if uses:
            f, scenes_using = max(uses.items(), key=lambda kv: (len(kv[1]), kv[0]))
            import soundfile as sf
            x, rate = sf.read(str(self.src / f), dtype="int16")
            sf.write(str(self.src / f), (x.astype("int32") * 4 // 5).astype("int16"), rate, subtype="PCM_16")
            r = self.run("sound-asset", prod(sp)); timings["sound-asset"] = r["seconds"]
            k = len(scenes_using)
            self.expect_counts("sound-asset", r, speech_new=0, compile_new=k, render_new=k, render_cached=n - k)
        g_before, gen_before = self.current(fid)
        before_files = {p.relative_to(gen_before).as_posix(): sha(p) for p in gen_before.rglob("*") if p.is_file()}

        mids = [i for i in range(n) if any("say" in t for t in doc["scenes"][i]["script"])]   # every scene with a line
        for i in mids:
            self.edit_line(doc, i, "as everyone knows")
        sp = self.screenplay(fid, doc)
        r = self.run("interrupt", prod(sp), kill_after_first_render=True); timings["interrupt"] = r["seconds"]
        self.check("interrupt", "killed after the first new render", r["killed"] and r["exit"] != 0, {"killed": r["killed"], "exit": r["exit"]})
        g_after, gen_after = self.current(fid)
        self.check("interrupt", "published generation unchanged", g_after == g_before, g_after)
        after_files = {p.relative_to(gen_after).as_posix(): sha(p) for p in gen_after.rglob("*") if p.is_file()}
        self.check("interrupt", "published files byte-identical", after_files == before_files, len(after_files))
        self.check("interrupt", "published generation still verifies", self.verify(gen_after) == "PASS", None)

        r = self.run("resume", prod(sp)); timings["resume"] = r["seconds"]
        c = self.expect_counts("resume", r)
        # speech not yet synthesized when the job was killed is synthesized now (a correct resume); never more than edited
        self.check("resume", "speech: only lines not finished before the kill", c["speech_new"] <= len(mids), c["speech_new"])
        self.check("resume", "renders: the pre-kill one is cached", c["render_new"] == len(mids) - 1 and c["render_cached"] == n - len(mids) + 1,
                   {"render_new": c["render_new"], "render_cached": c["render_cached"]})
        g_res, gen_res = self.current(fid)
        self.check("resume", "new generation published", g_res not in (None, g_before), g_res)

        bdir = self.src / "batch"
        bdir.mkdir(exist_ok=True)
        good = json.loads(sp.read_text(encoding="utf-8"))
        good["id"] = f"{fid}-batch"
        shutil.copy(self.src / "bg.svg", bdir / "bg.svg")
        if (self.src / "sfx").is_dir() and not (bdir / "sfx").exists():
            shutil.copytree(self.src / "sfx", bdir / "sfx")
        (bdir / "a-good.screenplay.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        bad = copy.deepcopy(good)
        bad["id"] = f"{fid}-invalid"
        bad["scenes"][0]["script"][0]["volume"] = 3            # unknown turn key: strict validation must reject it
        (bdir / "b-invalid.screenplay.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
        r = self.run("batch", ["batch", str(bdir), "--offline"]); timings["batch"] = r["seconds"]
        self.check("batch", "exit 1 (one item failed)", r["exit"] == 1, r["exit"])
        self.check("batch", "summary: OK good, FAIL invalid", bool(re.search(r"OK .*a-good", r["log"])) and bool(re.search(r"FAIL .*b-invalid", r["log"])), None)
        gb, genb = self.current(f"{fid}-batch")
        self.check("batch", "valid item published and verifies", genb is not None and self.verify(genb) == "PASS", gb)
        self.check("batch", "nothing produced for the invalid item", not (self.work / "out" / f"{fid}-invalid").exists(), None)

        docs = []
        for k, scene in (("c1", 0), ("c2", 1)):
            d = json.loads(sp.read_text(encoding="utf-8"))
            d["id"] = f"{fid}-{k}"
            text = self.edit_line(d, scene, f"in job {k}")
            docs.append((k, self.screenplay(f"{fid}-{k}", d), text, scene))
        t0 = time.perf_counter()
        logs = {k: self.logs / f"concurrent-{k}.log" for k, *_ in docs}
        procs = {k: subprocess.Popen([PY, "-m", "aethercartoon", *prod(p)], cwd=ROOT, env={**self.env, "AETHER_RENDER_WORKERS": "1"},
                                     stdout=open(logs[k], "w", encoding="utf-8"), stderr=subprocess.STDOUT) for k, p, *_ in docs}
        codes = {k: p.wait() for k, p in procs.items()}
        timings["concurrent"] = round(time.perf_counter() - t0, 1)
        for k, p, text, scene in docs:
            c = self.counts(logs[k].read_text(encoding="utf-8", errors="replace"))
            self.check(f"concurrent-{k}", "exit 0 and verified PASS", codes[k] == 0 and c["verified_pass"], {"exit": codes[k], **c})
            g, gen = self.current(f"{fid}-{k}")
            mf = json.loads((gen / "manifest.json").read_text(encoding="utf-8")) if gen else {}
            own = mf.get("film", {}).get("id") == f"{fid}-{k}" and text in json.dumps(mf, ensure_ascii=False)
            self.check(f"concurrent-{k}", "published film is its own (id + edited line)", own, g)
            self.check(f"concurrent-{k}", "no lock/cache errors", c["lock_or_cache_errors"] == 0, c["lock_or_cache_errors"])

        ok = sum(r["ok"] for r in self.results)
        summary = {"checks": len(self.results), "passed": ok, "failed": [r for r in self.results if not r["ok"]], "seconds": timings,
                   "fixture": self.base["id"], "scenes": n}
        (self.work / "operations.json").write_text(json.dumps({"summary": summary, "checks": self.results}, indent=1), encoding="utf-8")
        print(json.dumps(summary, indent=1))
        return summary


if __name__ == "__main__":
    a = sys.argv[1:]
    seed = Path(a[a.index("--seed-cache") + 1]) if "--seed-cache" in a else None
    Ops(Path(a[0]), Path(a[1]), seed).main()
