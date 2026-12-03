"""A2 regressions: content-addressed assets, validated cache objects, dependency provenance, --force.
Reproducers at the A1 head: docs/campaign-a/evidence/A2-repro.py (AC-02, AC-04, AC-05, AC-06, AC-11).
Media tests use real FFmpeg (installed in the CI unit job); no models or renderer are needed."""
import json
import os
import shutil
import struct
import subprocess
import sys
import types
import zlib
from pathlib import Path

import numpy as np
import kokoro_fake
import pytest
from kokoro_fake import FakeKokoro
import soundfile as sf

from aethercartoon import assets, cache, tts, util
from aethercartoon.config import AetherError, Settings
from aethercartoon.pipeline import STAMP, Producer
from aethercartoon.provenance import Provenance, csb_fingerprint

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def png(color: tuple, size=8) -> bytes:
    raw = b"".join(b"\x00" + bytes(color) * size for _ in range(size))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 0)) + chunk(b"IEND", b"")


def scene_with(image: str) -> dict:
    return {"background": {"image": image}, "script": [{"who": "a", "show": {"image": image}}]}


# ---------------------------------------------------------------- assets (AC-02, AC-12 paths) --
def test_same_name_same_size_same_mtime_different_bytes_changes_identity(tmp_path):
    img = tmp_path / "bg.png"
    img.write_bytes(png((255, 0, 0)))
    st = img.stat()
    first = assets.snapshot(scene_with("bg.png"), 0, tmp_path, [tmp_path])
    img.write_bytes(png((0, 0, 255)))
    os.utime(img, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert img.stat().st_size == st.st_size and img.stat().st_mtime_ns == st.st_mtime_ns
    second = assets.snapshot(scene_with("bg.png"), 0, tmp_path, [tmp_path])
    assert first[0].sha256 != second[0].sha256 and first[0].name != second[0].name


def test_snapshot_rewrites_paths_and_dedupes(tmp_path):
    (tmp_path / "bg.png").write_bytes(png((1, 2, 3)))
    sc = scene_with("bg.png")
    snap = assets.snapshot(sc, 0, tmp_path, [tmp_path])
    assert len(snap) == 1 and sc["background"]["image"] == sc["script"][0]["show"]["image"] == snap[0].name
    assert snap[0].name.startswith("assets/") and snap[0].sha256 in util.sha256_bytes(snap[0].data)


def test_written_bytes_are_the_hashed_bytes_even_if_source_changes(tmp_path):
    img = tmp_path / "bg.png"
    img.write_bytes(png((9, 9, 9)))
    snap = assets.snapshot(scene_with("bg.png"), 0, tmp_path, [tmp_path])
    img.write_bytes(png((200, 9, 9)))                       # source edited after the snapshot (TOCTOU)
    out = tmp_path / "build"
    assets.write(snap, out)
    assert util.sha256_file(out / snap[0].name) == snap[0].sha256


@pytest.mark.parametrize("ref,match", [
    ("https://example.com/a.png", "is a URL"),
    ("data:image/png;base64,AAAA", "is a URL"),
    ("//server/share/a.png", "is a URL"),
    ("missing.png", "file not found"),
    ("../outside.png", "outside the allowed asset roots"),
    ("con.png", "reserved device name"),
    ("notes.txt", "unsupported type"),
])
def test_asset_reference_rejections(tmp_path, ref, match):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside.png").write_bytes(png((1, 1, 1)))
    (root / "notes.txt").write_text("x")
    with pytest.raises(AetherError, match=match):
        assets.snapshot(scene_with(ref), 0, root, [root])


def test_absolute_path_outside_roots_rejected_and_allowed_with_extra_root(tmp_path):
    root, extra = tmp_path / "root", tmp_path / "extra"
    root.mkdir(); extra.mkdir()
    (extra / "a.png").write_bytes(png((5, 5, 5)))
    with pytest.raises(AetherError, match="outside the allowed asset roots"):
        assets.snapshot(scene_with(str(extra / "a.png")), 0, root, [root])
    assert assets.snapshot(scene_with(str(extra / "a.png")), 0, root, [root, extra])


def _link_dir(link: Path, target: Path) -> None:
    if sys.platform == "win32":      # a junction needs no symlink privilege
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        os.symlink(target, link)


def test_symlink_or_junction_escape_rejected(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "secret"
    root.mkdir(); outside.mkdir()
    (outside / "x.png").write_bytes(png((7, 7, 7)))
    _link_dir(root / "link", outside)
    with pytest.raises(AetherError, match="outside the allowed asset roots"):
        assets.snapshot(scene_with("link/x.png"), 0, root, [root])


# ------------------------------------------------------------- cache objects (AC-05) ----------
def _mp4(path: Path, seconds=2):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=160x120:rate=24", "-f", "lavfi",
                    "-i", "sine=frequency=440", "-t", str(seconds), "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


KEY = "a" * 64


@ffmpeg
def test_truncated_media_with_valid_header_fails_publication_validation(tmp_path):
    good = tmp_path / "g.mp4"
    _mp4(good)
    bad = tmp_path / "b.mp4"
    bad.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    assert util.media_ok(bad) or True                       # v0.1 predicate may still accept it (A2-repro)
    with pytest.raises(AetherError):
        cache.validate_media(bad, need_audio=True)
    assert cache.validate_media(good, need_audio=True, width=160, height=120, fps=24)["video"]["frames"] == 48


@ffmpeg
def test_cache_hit_requires_matching_digest_and_quarantines_corruption(tmp_path):
    store = cache.CacheStore(tmp_path, "renders", ".mp4")
    src = tmp_path / "x.mp4"
    _mp4(src)
    store.publish(KEY, src, cache.validate_media(src, need_audio=True))
    assert store.lookup(KEY, cache.media_meta_unchanged)
    obj = store.path(KEY)
    data = bytearray(obj.read_bytes())
    data[len(data) // 2] ^= 0xFF                            # same size, one byte flipped
    obj.write_bytes(bytes(data))
    assert store.lookup(KEY, cache.media_meta_unchanged) is None
    assert not obj.exists() and list((tmp_path / "quarantine" / "renders").iterdir())
    assert store.events[-1]["reason"] == "content digest mismatch"


@pytest.mark.parametrize("damage,reason", [
    (lambda s: s.record_path(KEY).write_text("{not json"), "unreadable record"),
    (lambda s: s.record_path(KEY).unlink(), "object without record"),
    (lambda s: s.path(KEY).unlink(), "record without object"),
    (lambda s: s.record_path(KEY).write_text(json.dumps({**json.loads(s.record_path(KEY).read_text()), "key": "b" * 64})),
     "record key differs"),
    (lambda s: s.record_path(KEY).write_text(json.dumps({**json.loads(s.record_path(KEY).read_text()), "schema": 0})), "schema/stage"),
])
def test_cache_record_damage_is_a_miss(tmp_path, damage, reason):
    store = cache.CacheStore(tmp_path, "parts", ".bin")
    f = tmp_path / "f.bin"
    f.write_bytes(b"payload")
    store.publish(KEY, f, {})
    damage(store)
    assert store.lookup(KEY) is None
    assert reason in store.events[-1]["reason"]


def test_short_keys_rejected(tmp_path):
    with pytest.raises(AetherError, match="invalid key"):
        cache.CacheStore(tmp_path, "x", ".bin").path("abc123")


# ------------------------------------------------------------- speech (AC-05, AC-06, AC-11) ----
@pytest.fixture()
def engine_factory(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    (models / "kokoro-v1.0.onnx").write_bytes(b"model")
    (models / "voices-v1.0.bin").write_bytes(b"voices")
    kokoro_fake.install(monkeypatch)
    return lambda **kw: tts.SpeechEngine(Settings(models_dir=models, cache_dir=tmp_path / "cache"), **kw)


def test_force_bypasses_speech_cache(engine_factory):
    engine_factory().speak("Hi.", "af_heart")
    engine_factory().speak("Hi.", "af_heart")
    assert FakeKokoro.calls == 1
    forced = engine_factory(force=True)
    clip = forced.speak("Hi.", "af_heart")
    assert FakeKokoro.calls == 2 and not clip.cached and forced.stats["synthesized"] == 1


def test_tampered_or_truncated_wav_is_resynthesized(engine_factory):
    eng = engine_factory()
    clip = eng.speak("Hello.", "af_heart")
    data = bytearray(clip.path.read_bytes())
    data[-10] ^= 0x55                                       # same size, different bytes
    clip.path.write_bytes(bytes(data))
    again = engine_factory().speak("Hello.", "af_heart")
    assert not again.cached and FakeKokoro.calls == 2
    header = again.path.read_bytes()[:44]
    again.path.write_bytes(header + b"\x00\x01" * 10)       # valid header, truncated data
    rec = json.loads(again.path.with_suffix(".json").read_text())
    rec["bytes"], rec["sha256"] = again.path.stat().st_size, util.sha256_file(again.path)   # even a consistent record
    again.path.with_suffix(".json").write_text(json.dumps(rec))
    third = engine_factory().speak("Hello.", "af_heart")
    assert not third.cached and FakeKokoro.calls == 3


def test_speed_precision_and_runtime_identity_in_key(engine_factory):
    eng = engine_factory()
    assert eng.key("Hi", "af_heart", 1.0, "en-us") != eng.key("Hi", "af_heart", 1.0004, "en-us")
    k = eng.key("Hi", "af_heart", 1.0, "en-us")
    eng._identity = {**eng.identity(), "onnxruntime": "0.0.0-other"}
    assert eng.key("Hi", "af_heart", 1.0, "en-us") != k


def test_validate_wav_rejects_header_sample_mismatch(tmp_path):
    p = tmp_path / "a.wav"
    sf.write(p, 0.2 * np.ones(2400, dtype=np.float32), 24000, subtype="PCM_16")
    meta = cache.validate_wav(p)
    p.write_bytes(p.read_bytes()[:-1000])
    with pytest.raises(AetherError):
        cache.validate_wav(p, meta)


# ------------------------------------------------------------- provenance (AC-04, AC-11) ------
def _git(root, *a):
    subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)


@pytest.fixture()
def fake_csb(tmp_path):
    root = tmp_path / "csb"
    (root / "tools" / "scenelib").mkdir(parents=True)
    (root / "dist").mkdir()
    (root / "tools" / "scene.py").write_text("print('scene')\n")
    (root / "tools" / "scenelib" / "a.py").write_text("x = 1\n")
    (root / "dist" / "character.slim.js").write_text("rig v1\n")
    (root / "README.md").write_text("docs\n")
    _git(root, "init", "-q")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    return root


def test_fingerprint_tracks_relevant_content_not_head_only(fake_csb):
    base = csb_fingerprint(fake_csb)
    assert base["dirty"] == [] and len(base["content_sha256"]) == 64
    (fake_csb / "README.md").write_text("other docs\n")                       # unrelated: no rebuild
    unrelated = csb_fingerprint(fake_csb)
    assert unrelated["content_sha256"] == base["content_sha256"] and unrelated["dirty"] == []
    (fake_csb / "dist" / "character.slim.js").write_text("rig v2\n")         # built bundle edited, HEAD unchanged
    dirty = csb_fingerprint(fake_csb)
    assert dirty["commit"] == base["commit"] and dirty["content_sha256"] != base["content_sha256"]
    assert dirty["dirty"] == ["dist/character.slim.js"]
    (fake_csb / "tools" / "scenelib" / "new.py").write_text("y = 2\n")       # untracked relevant file
    assert "tools/scenelib/new.py" in csb_fingerprint(fake_csb)["dirty"]


@pytest.mark.parametrize("relative", [
    "foundry/b11-cast.mjs", "foundry/core.mjs", "foundry/collections/b113-people.json",
    "foundry/collections/b72-catalog.json", "foundry/collections/b9-environments.json",
])
def test_foundry_inputs_invalidate_compositions_and_fail_strict_policy(fake_csb, relative):
    """The native compiler executes Foundry modules and resolves their catalogs outside dist/."""
    path = fake_csb / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("original\n", encoding="utf-8")
    _git(fake_csb, "add", "--", relative)
    _git(fake_csb, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "foundry fixture")
    before = csb_fingerprint(fake_csb)
    settings = Settings(char_root=fake_csb)
    settings.lock["dependencies"]["character-skill-build"]["commit"] = before["commit"]
    _prov(settings, "strict", before).check()

    # Same HEAD and filename, different executed module / catalog bytes.
    path.write_text("changed\n", encoding="utf-8")
    after = csb_fingerprint(fake_csb)
    assert before["commit"] == after["commit"]
    assert after["content_sha256"] != before["content_sha256"]
    assert relative in after["dirty"]
    with pytest.raises(AetherError, match="uncommitted relevant changes"):
        _prov(settings, "strict", after).check()


def _prov(settings, mode, csb):
    p = Provenance.__new__(Provenance)
    p.s, p.mode, p.csb, p.hyperframes = settings, mode, csb, settings.hyperframes_version
    p.renderer = {"ok": True, "problem": None}
    return p


def test_strict_policy_rejects_dirty_or_unpinned_and_dev_marks_output(fake_csb):
    s = Settings(char_root=fake_csb)
    fp = csb_fingerprint(fake_csb)
    with pytest.raises(AetherError, match="aether.lock.json pins"):
        _prov(s, "strict", fp).check()
    s.lock = {**s.lock, "dependencies": {**s.lock["dependencies"], "character-skill-build": {**s.lock["dependencies"]["character-skill-build"], "commit": fp["commit"]}}}
    clean = _prov(s, "strict", fp)
    clean.check()
    assert clean.release_qualified
    (fake_csb / "dist" / "character.slim.js").write_text("rig v3\n")
    with pytest.raises(AetherError, match="uncommitted relevant changes"):
        _prov(s, "strict", csb_fingerprint(fake_csb)).check()
    dev = _prov(s, "dev", csb_fingerprint(fake_csb))
    dev.check()
    assert not dev.release_qualified and dev.problems


# ------------------------------------------------------------- compiled composition -----------
@pytest.mark.parametrize("damage", ["edit", "delete", "extra", "stamp"])
def test_composition_reuse_requires_every_file_digest(tmp_path, damage):
    comp = tmp_path / "composition"
    comp.mkdir()
    (comp / "index.html").write_text("<html>")
    (comp / "timings.json").write_text("{}")
    files = {f.name: util.sha256_file(f) for f in comp.iterdir()}
    (comp / STAMP).write_text(json.dumps({"key": KEY, "files": files}))
    assert Producer._composition_valid(comp, KEY)
    assert not Producer._composition_valid(comp, "b" * 64)
    {"edit": lambda: (comp / "index.html").write_text("<html >"),
     "delete": lambda: (comp / "timings.json").unlink(),
     "extra": lambda: (comp / "stray.js").write_text("x"),
     "stamp": lambda: (comp / STAMP).write_text("{")}[damage]()
    assert not Producer._composition_valid(comp, KEY)


def test_compile_key_depends_on_asset_bytes_and_speech(tmp_path):
    """A9 mutation finding (operator cache_omit_assets survived the unit suite): the composition key must change when
    a referenced asset's BYTES change (same name, same field) or a speech WAV changes, and only then."""
    from aethercartoon.pipeline import compile_key

    scene = {"id": "s1", "background": {"image": "room.png"}}
    img = tmp_path / "room.png"
    img.write_bytes(png((200, 10, 10)))
    snap1 = assets.snapshot(json.loads(json.dumps(scene)), 0, tmp_path, [tmp_path])
    img.write_bytes(png((10, 200, 10)))
    snap2 = assets.snapshot(json.loads(json.dumps(scene)), 0, tmp_path, [tmp_path])
    assert [a.field for a in snap1] == [a.field for a in snap2] and snap1[0].sha256 != snap2[0].sha256
    speech = [{"sha256": "a" * 64}]
    k1 = compile_key(scene, snap1, speech, {"csb": "x"}, {"backend": "spectral"})
    assert k1 == compile_key(scene, snap1, speech, {"csb": "x"}, {"backend": "spectral"})
    assert k1 != compile_key(scene, snap2, speech, {"csb": "x"}, {"backend": "spectral"})
    assert k1 != compile_key(scene, snap1, [{"sha256": "b" * 64}], {"csb": "x"}, {"backend": "spectral"})
