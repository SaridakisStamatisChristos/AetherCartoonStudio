"""A5 measurement: Rhubarb vs spectral (and amplitude) mouth cues on the SAME sample set, scored by the A4 oracles.

usage: python A5-measure.py <scratch> <generation-dir>... [--rendered BACKEND:LABEL=GEN_DIR ...]

Part 1 (cue level). The sample set is every source speech clip (scenes/*/<who>-<key>.wav) of the given generations, with
the line's text from the manifest. Each clip is run through the PINNED upstream cue generator
(character-skill-build tools/cues.py) with --method rhubarb, rhubarb + --dialog (the transcript; not exposed by the pinned
scene.py, so measured here only), spectral and amplitude. Rhubarb runs twice to test determinism. Scores:
  * structure: the A4 cue rules (verify.cue_structure_problems: contiguous, finite, known shapes, from 0, ends closed,
    length = WAV);
  * phi / peak lag: verify.cue_audio_agreement (open shapes vs voiced 10 ms frames of the clip);
  * alignment-free phoneme-class proxies against espeak-ng phonemes of the text (the TTS front end, independent of the
    cue generators): bilabials p/b/m vs closed-lip runs (A) inside the speech, labiodentals f/v vs G shapes, rounded
    vowels vs F shapes. Counts only: there is no timed phoneme reference (no forced aligner), so these are NOT accuracy;
  * shape changes per second, compute seconds per audio second.
Part 1b (phi oracle on labelled cue data). Positives: each clip's own cues per backend. Negatives built from them:
cues 0.3 s late, 0.3 s early, and another clip's cues (same backend) fitted to this clip's length. Each is judged by the
A4 cue/audio rule (phi >= CUE_PHI_MIN and no displacement beyond +-CUE_PEAK_LAG_S better by > CUE_PHI_MARGIN), with the
A4 shape classes (A = closed) and with closed-lip A treated as neutral (left out of the correlation). Clips of films
whose id starts with a holdout prefix (--holdout, default a-day-out) are reported separately.
Part 2 (rendered). For each --rendered generation: its verify.json mouth (r, contrast) and cues (phi) per line, i.e. the
A4 rendered-frame oracle applied to films produced with each backend.

Writes only under <scratch>; prints a JSON summary. Needs the pinned character-skill-build and Rhubarb (aether
install-rhubarb) for the rhubarb rows.
"""
from __future__ import annotations

import json
import re
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from aethercartoon import avaudio, lipsync  # noqa: E402
from aethercartoon import verify as V  # noqa: E402
from aethercartoon.config import Settings  # noqa: E402
from aethercartoon.publish import resolve  # noqa: E402

BACKENDS = ("rhubarb", "rhubarb+dialog", "spectral", "amplitude")
ROUNDED = ("uː", "ʊ", "oʊ", "w", "ɔ", "ɔː", "oː")


def _phonemes(text: str) -> str:
    from kokoro_onnx.tokenizer import Tokenizer

    return Tokenizer().phonemize(text, "en-us")


def _expected(ph: str) -> dict:
    return {"bilabial": sum(ph.count(c) for c in "pbm"), "labiodental": sum(ph.count(c) for c in "fv"),
            "rounded": sum(len(re.findall(re.escape(v), ph)) for v in ROUNDED if v not in ("ɔ",)) + len(re.findall(r"ɔ(?!ː)", ph))}


def _runs(cues: list, shape: str, inside: bool = True) -> int:
    """Maximal runs of `shape`; with inside=True only those strictly between the first and last open cue."""
    opens = [i for i, c in enumerate(cues) if c["value"] in V.OPEN]
    lo, hi = (opens[0], opens[-1]) if opens and inside else (-1, len(cues))
    n, prev = 0, None
    for i, c in enumerate(cues):
        if c["value"] == shape and prev != shape and lo < i < hi:
            n += 1
        prev = c["value"]
    return n


def _cues(settings: Settings, wav: Path, text: str, method: str, out: Path) -> tuple[dict | None, float, str | None]:
    char_root = settings.require_char_root()
    env = settings.env()
    env.pop("RHUBARB", None)
    ident = lipsync.identify(settings)
    if method.startswith("rhubarb"):
        if not (ident and ident["pinned"]):
            return None, 0.0, "pinned Rhubarb not installed"
        env["RHUBARB"] = str(ident["_exe"])
    cmd = [sys.executable, str(char_root / "tools" / "cues.py"), str(wav), "-o", str(out), "--method", method.split("+")[0], "--text", text]
    if method == "rhubarb+dialog":
        dlg = out.with_suffix(".txt")
        dlg.write_text(text, encoding="utf-8")
        cmd += ["--dialog", str(dlg)]
    t = time.perf_counter()
    p = subprocess.run(cmd, cwd=char_root, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt = time.perf_counter() - t
    if p.returncode != 0:
        return None, dt, (p.stderr.strip().splitlines() or ["?"])[-1][:200]
    return json.loads(out.read_text(encoding="utf-8")), dt, None


def _shift(mc: list, d: float, length: float) -> list:
    """Cues moved by d seconds (d > 0: late), clipped to [0, length], filled with X; contiguous."""
    out = [{"start": 0.0, "end": max(0.0, d), "value": "X"}] if d > 0 else []
    for c in mc:
        s, e = max(0.0, c["start"] + d), min(length, c["end"] + d)
        if e > s:
            out.append({"start": s, "end": e, "value": c["value"]})
    if out and out[-1]["end"] < length:
        out.append({"start": out[-1]["end"], "end": length, "value": "X"})
    return [c for c in out if c["end"] > c["start"]]


def _foreign(mc: list, length: float) -> list:
    return _shift(mc, 0.0, length)


def _decide(a: dict) -> bool:
    return a["phi"] >= V.CUE_PHI_MIN and not (a["best_far_phi"] is not None and a["best_far_phi"] > a["phi"] + V.CUE_PHI_MARGIN)


VARIANTS = {"A4 (A closed)": frozenset(), "A neutral": frozenset("A")}


def phi_calibration(items: list, holdout: tuple) -> dict:
    """items: (film, clip_id, backend, pcm, length, mouthCues). Labelled positives/negatives, both phi variants."""
    by_backend = {}
    for it in items:
        by_backend.setdefault(it[2], []).append(it)
    res = {}
    for vname, neutral in VARIANTS.items():
        tab = {}
        for b, its in by_backend.items():
            for i, (film, cid, _, pcm, length, mc) in enumerate(its):
                part = "holdout" if film.startswith(holdout) else "calibration"
                other = its[(i + 1) % len(its)][5] if len(its) > 1 else None
                cases = [("positive", mc), ("late_0.3s", _shift(mc, 0.3, length)), ("early_0.3s", _shift(mc, -0.3, length))]
                if other is not None:
                    cases.append(("other_clip", _foreign(other, length)))
                for label, cues in cases:
                    a = V.cue_audio_agreement(pcm, avaudio.SR, cues, neutral=neutral)
                    ok = _decide(a)
                    cell = tab.setdefault(b, {}).setdefault(part, {}).setdefault(label, {"n": 0, "pass": 0, "phi": []})
                    cell["n"] += 1
                    cell["pass"] += ok
                    cell["phi"].append(a["phi"])
                    if label == "positive" and not ok:
                        cell.setdefault("false_fail", []).append(f"{film}:{cid}")
        for b in tab:
            for part in tab[b]:
                for label, cell in tab[b][part].items():
                    ph = cell.pop("phi")
                    cell["phi_min"], cell["phi_median"], cell["phi_max"] = min(ph), round(st.median(ph), 3), max(ph)
        res[vname] = tab
    return res


def cue_level(scratch: Path, gens: list[Path], settings: Settings, holdout: tuple = ("a-day-out",)) -> dict:
    import soundfile as sf

    rows, clips_seen, items = [], set(), []
    for gen in gens:
        gen = resolve(gen)
        mf = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
        for sc in mf["scenes"]:
            for sp in sc.get("speech", []):
                wav = gen / sc["evidence"] / Path(sp["file"]).name
                if not wav.is_file() or sp["sha256"] in clips_seen:
                    continue
                clips_seen.add(sp["sha256"])
                info = sf.info(str(wav))
                length = info.frames / info.samplerate
                pcm = avaudio.decode(wav)
                ph = _phonemes(sp["text"])
                exp = _expected(ph)
                for b in BACKENDS:
                    out = scratch / "cues" / f"{sp['sha256'][:12]}.{b}.json"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    data, dt, err = _cues(settings, wav, sp["text"], b, out)
                    row = {"film": mf["film"]["id"], "who": sp["who"], "voice": sp["voice"], "text": sp["text"], "seconds": round(length, 2),
                           "backend": b, "error": err}
                    if data:
                        mc = data["mouthCues"]
                        agr = V.cue_audio_agreement(pcm, avaudio.SR, mc)
                        hist = {}
                        for c in mc:
                            hist[c["value"]] = round(hist.get(c["value"], 0) + c["end"] - c["start"], 2)
                        row.update(structure=V.cue_structure_problems(data["metadata"], mc, length), phi=agr["phi"], peak_lag_s=agr["peak_lag_s"],
                                   changes_per_s=round(len(mc) / max(length, 1e-6), 2), shapes=hist, compute_rtf=round(dt / max(length, 1e-6), 3),
                                   expected=exp, closures=_runs(mc, "A"), g_runs=_runs(mc, "G", False), f_runs=_runs(mc, "F", False))
                        items.append((mf["film"]["id"], sp["sha256"][:8], b, pcm, length, mc))
                        if b == "rhubarb":
                            again, _, _ = _cues(settings, wav, sp["text"], b, out.with_name(out.stem + ".again.json"))
                            row["deterministic"] = bool(again) and again["mouthCues"] == mc
                    rows.append(row)
    summary = {}
    for b in BACKENDS:
        r = [x for x in rows if x["backend"] == b and not x["error"]]
        if not r:
            summary[b] = {"n": 0, "errors": sorted({x["error"] for x in rows if x["backend"] == b})}
            continue
        bil = sum(x["expected"]["bilabial"] for x in r)
        lab = sum(x["expected"]["labiodental"] for x in r)
        rnd = sum(x["expected"]["rounded"] for x in r)
        summary[b] = {"n": len(r), "errors": len([x for x in rows if x["backend"] == b and x["error"]]),
                      "structure_failures": sum(bool(x["structure"]) for x in r),
                      "phi_median": round(st.median(x["phi"] for x in r), 3), "phi_min": min(x["phi"] for x in r),
                      "below_A4_phi_threshold": sum(x["phi"] < V.CUE_PHI_MIN for x in r),
                      "max_abs_peak_lag_s": max(abs(x["peak_lag_s"]) for x in r),
                      "changes_per_s_median": round(st.median(x["changes_per_s"] for x in r), 2),
                      "closures_per_bilabial": round(sum(x["closures"] for x in r) / max(bil, 1), 2),
                      "g_runs_per_labiodental": round(sum(x["g_runs"] for x in r) / max(lab, 1), 2),
                      "f_runs_per_rounded": round(sum(x["f_runs"] for x in r) / max(rnd, 1), 2),
                      "shapes_used": sorted({k for x in r for k in x["shapes"]}),
                      "compute_rtf_median": round(st.median(x["compute_rtf"] for x in r), 3),
                      "deterministic": None if b != "rhubarb" else all(x.get("deterministic") for x in r)}
    return {"clips": len(clips_seen), "phi_calibration": phi_calibration(items, holdout), "expected_totals": {k: sum(x["expected"][k] for x in rows if x["backend"] == "spectral") for k in ("bilabial", "labiodental", "rounded")},
            "summary": summary, "rows": rows}


def rendered(specs: list[str]) -> dict:
    out = {}
    for spec in specs:
        label, path = spec.split("=", 1)
        gen = resolve(Path(path))
        rep = json.loads((gen / "verify.json").read_text(encoding="utf-8"))
        mf = json.loads((gen / "manifest.json").read_text(encoding="utf-8"))
        c = rep["checks"]
        out[label] = {"status": rep["status"], "lipsync": mf.get("lipsync", {}).get("selected"),
                      "mouth": [(x["who"], x.get("r"), x.get("contrast"), x["status"]) for x in c["mouth"].get("lines", [])],
                      "cue_phi": [x.get("audio_agreement", {}).get("phi") if x.get("audio_agreement") else None for x in c["cues"].get("lines", [])]}
        ms = [x[1] for x in out[label]["mouth"] if x[1] is not None]
        out[label]["mouth_r_min"] = min(ms) if ms else None
        out[label]["mouth_r_median"] = round(st.median(ms), 3) if ms else None
    return out


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__)
        return 2
    scratch = Path(args[0]).resolve()
    rendered_specs, gens, i = [], [], 1
    while i < len(args):
        if args[i] == "--rendered":
            rendered_specs.append(args[i + 1])
            i += 2
        else:
            gens.append(Path(args[i]))
            i += 1
    s = Settings()
    res = {"rhubarb": {k: v for k, v in (lipsync.identify(s) or {}).items() if not k.startswith("_")},
           "cue_level": cue_level(scratch, gens, s), "rendered": rendered(rendered_specs)}
    (scratch / "A5-measure.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "cue_level"} | {"cue_level": {k: v for k, v in res["cue_level"].items() if k != "rows"}},
                     indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
