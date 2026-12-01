"""A9 targeted mutation operators (docs/CAMPAIGN-A.md A9): each one replaces ONE production behaviour at run time, so
the test suite can be checked for detecting it. Nothing in the source tree is edited.

Applied by docs/campaign-a/evidence/A9-mutation.py through a generated `sitecustomize.py` on PYTHONPATH (so child
Python processes started by tests run the same mutant): `AETHER_MUTANT=<name>` selects the operator. This module is
test tooling only: the production package never reads AETHER_MUTANT.

Operator families (the A9 list): cache input omission, lock bypass, false success, stale artifacts, timestamp shifts,
missing audio, wrong actor, suppressed verifier failure, offline network attempt.
"""
from __future__ import annotations

import dataclasses
import functools


def _wrap(obj, name, make):
    orig = getattr(obj, name)
    setattr(obj, name, make(orig))


# ------------------------------------------------------------------------------------ cache input omission
def cache_omit_voice():
    """Speech cache key ignores the voice: a line re-voiced in the library reuses the old actor's WAV."""
    from aethercartoon import tts
    _wrap(tts, "speech_key", lambda f: functools.wraps(f)(lambda text, voice, speed, lang, identity: f(text, "*", speed, lang, identity)))


def cache_omit_assets():
    """Composition key ignores asset digests: an edited image/sound keeps the stale composition."""
    from aethercartoon import pipeline

    def make(f):
        def h(obj):
            if isinstance(obj, dict) and "scene" in obj and "assets" in obj:
                obj = {k: v for k, v in obj.items() if k != "assets"}
            return f(obj)
        return h
    _wrap(pipeline, "stable_hash", make)


def cache_omit_tts_identity():
    """Speech cache key ignores the TTS runtime identity (model / runtime change keeps old WAVs)."""
    from aethercartoon import tts
    _wrap(tts, "speech_key", lambda f: functools.wraps(f)(lambda text, voice, speed, lang, identity: f(text, voice, speed, lang, {})))


# ------------------------------------------------------------------------------------------------ lock bypass
def lock_bypass():
    """Inter-process locks always 'succeed' without locking."""
    from aethercartoon import locking
    locking.FileLock._try = lambda self: True


# ---------------------------------------------------------------------------------------------- false success
def false_success_status():
    """Every verification report counts as PASS (a failed film is published)."""
    from aethercartoon import verify
    verify.status_of = lambda report: "PASS"


def false_success_cli():
    """`aether verify` exits 0 even when verification fails."""
    from aethercartoon import cli
    _wrap(cli, "cmd_verify", lambda f: functools.wraps(f)(lambda a: (f(a), 0)[1]))


# --------------------------------------------------------------------------------------------- stale artifacts
def stale_cache_no_digest():
    """Cache lookup trusts any existing object + record: no size / digest / record-key check (stale or tampered reuse)."""
    import json

    from aethercartoon import cache

    def lookup(self, key, check_meta=None):
        obj, rec = self.path(key), self.record_path(key)
        if obj.exists() and rec.exists():
            try:
                return json.loads(rec.read_text(encoding="utf-8"))
            except ValueError:
                return None
        return None
    cache.CacheStore.lookup = lookup


def stale_pointer():
    """A verified generation is moved to generations/ but CURRENT.json keeps pointing at the previous one."""
    from aethercartoon import publish

    def make(f):
        def settle(out_dir, gid, cand, state, film_sha=None):
            return _no_pointer(out_dir, gid, cand) if state == "verified" else f(out_dir, gid, cand, state, film_sha)
        return settle

    def _no_pointer(out_dir, gid, cand):
        import os
        from pathlib import Path
        dest = Path(out_dir) / "generations" / gid
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(cand, dest)
        return dest
    _wrap(publish, "settle", make)


# --------------------------------------------------------------------------------------------- timestamp shifts
def timestamp_srt_shift():
    """Subtitle timestamps written 100 ms late."""
    from aethercartoon import srt
    _wrap(srt, "stamp", lambda f: functools.wraps(f)(lambda t: f(t + 0.1)))


def timestamp_audio_shift():
    """Scene audio delayed 100 ms against its video when a scene part is normalized."""
    from aethercartoon import pipeline

    def make(f):
        def cmd(raw, info, width, height, fps, out):
            c = list(f(raw, info, width, height, fps, out))
            if info.get("audio") and "-af" not in c:
                i = c.index("-c:a")
                c[i:i] = ["-af", "adelay=100:all=1"]
            return c
        return cmd
    _wrap(pipeline, "normalize_cmd", make)


# ------------------------------------------------------------------------------------------------ missing audio
def missing_audio():
    """Scene parts are normalized without their audio stream."""
    from aethercartoon import pipeline

    def make(f):
        def cmd(raw, info, width, height, fps, out):
            c = list(f(raw, info, width, height, fps, out))
            if "-map" in c:
                j = [k for k, x in enumerate(c) if x == "-map"][-1]
                del c[j:j + 2]
                c[c.index("-c:a"):c.index("-c:a") + 2] = ["-an"]
            return c
        return cmd
    _wrap(pipeline, "normalize_cmd", make)


# -------------------------------------------------------------------------------------------------- wrong actor
def wrong_actor():
    """Spoken lines get the voice of another speaker in the scene (voices rotated among distinct speakers)."""
    from aethercartoon import screenplay

    def make(f):
        def scene(*a, **k):
            sp = f(*a, **k)
            voices = []
            for ln in sp.lines:
                if ln.voice not in voices:
                    voices.append(ln.voice)
            if len(voices) > 1:
                rot = {v: voices[(i + 1) % len(voices)] for i, v in enumerate(voices)}
                sp.lines[:] = [dataclasses.replace(ln, voice=rot[ln.voice]) for ln in sp.lines]
            return sp
        return scene
    _wrap(screenplay, "_scene", make)


# ----------------------------------------------------------------------------------- suppressed verifier failure
def suppressed_check_failure():
    """The film's verification status ignores failed checks (a report with a FAIL check says PASS)."""
    from aethercartoon import verify

    def make(f):
        def run(*a, **k):
            rep = f(*a, **k)
            if rep.get("status") == "FAIL":
                rep = {**rep, "status": "PASS", "pass": True}
            return rep
        return run
    _wrap(verify, "_verify", make)


def suppressed_dialogue_failure():
    """The dialogue check (speech present, in place, right voice) never FAILs."""
    from aethercartoon import avaudio

    def make(f):
        def check(*a, **k):
            dlg, mix = f(*a, **k)
            if dlg.get("status") == "FAIL":
                dlg = {**dlg, "status": "PASS", "pass": True}
            return dlg, mix
        return check
    _wrap(avaudio, "check_dialogue", make)


# -------------------------------------------------------------------------------------- offline network attempt
def offline_env_dropped():
    """--offline no longer constrains child processes (no offline flags, no dead proxy): they may reach the network."""
    from aethercartoon import config

    def make(f):
        def env(self):
            was = self.offline
            object.__setattr__(self, "offline", False)
            try:
                return f(self)
            finally:
                object.__setattr__(self, "offline", was)
        return env
    _wrap(config.Settings, "env", make)


def offline_audit_blind():
    """The composition network audit finds nothing (remote URLs reach the renderer, even --offline)."""
    from aethercartoon import offline_audit, pipeline
    offline_audit.audit_text = lambda text, rel: []
    offline_audit.audit_composition = lambda comp: []
    pipeline.audit_composition = lambda comp: []


OPERATORS = {
    "cache_omit_voice": ("cache input omission", cache_omit_voice),
    "cache_omit_assets": ("cache input omission", cache_omit_assets),
    "cache_omit_tts_identity": ("cache input omission", cache_omit_tts_identity),
    "lock_bypass": ("lock bypass", lock_bypass),
    "false_success_status": ("false success", false_success_status),
    "false_success_cli": ("false success", false_success_cli),
    "stale_cache_no_digest": ("stale artifacts", stale_cache_no_digest),
    "stale_pointer": ("stale artifacts", stale_pointer),
    "timestamp_srt_shift": ("timestamp shifts", timestamp_srt_shift),
    "timestamp_audio_shift": ("timestamp shifts", timestamp_audio_shift),
    "missing_audio": ("missing audio", missing_audio),
    "wrong_actor": ("wrong actor", wrong_actor),
    "suppressed_check_failure": ("suppressed verifier failure", suppressed_check_failure),
    "suppressed_dialogue_failure": ("suppressed verifier failure", suppressed_dialogue_failure),
    "offline_env_dropped": ("offline network attempt", offline_env_dropped),
    "offline_audit_blind": ("offline network attempt", offline_audit_blind),
}


def apply(name: str) -> None:
    OPERATORS[name][1]()
