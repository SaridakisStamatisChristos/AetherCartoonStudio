"""A6 / AC-11: the pinned HyperFrames runtime is verified (never installed) at production time; any drift is a
strict-policy failure; a failed provisioning never damages a working install. Model- and network-free."""
import json
import re
from pathlib import Path

import pytest

from aethercartoon import renderer
from aethercartoon.config import AetherError, Settings
from aethercartoon.provenance import Provenance

VERSION = "0.9.52"


def _fake_install(root: Path, s: Settings) -> Path:
    """A provisioned-looking runtime: CLI entry + a dependency file + a browser tree, stamped like install()."""
    d = root / "tools" / "hyperframes" / VERSION
    (d / "node_modules" / "hyperframes" / "bin").mkdir(parents=True)
    (d / "node_modules" / "hyperframes" / "bin" / "hyperframes.mjs").write_text("// cli\n")
    (d / "node_modules" / "dep").mkdir()
    (d / "node_modules" / "dep" / "index.js").write_text("module.exports = 1\n")
    broot = d / "hf-cache" / "chrome" / "chrome-headless-shell" / "plat-152.0.7977.30"
    (broot / "sub").mkdir(parents=True)
    exe = broot / "sub" / renderer._browser_exe_name()
    exe.write_bytes(b"browser")
    (broot / "sub" / "lib.so").write_bytes(b"lib")
    rec = {"stamp_version": renderer.STAMP_VERSION, "version": VERSION, "lock_sha256": renderer.lock_sha256(s),
           "cli_tree": renderer.tree_digest(d / "node_modules"),
           "browser": {"version": "152.0.7977.30", "path": exe.relative_to(d).as_posix(), "root": broot.relative_to(d).as_posix(),
                       "tree": renderer.tree_digest(broot), "files": renderer.tree_files(broot)}}
    (d / renderer.STAMP).write_text(json.dumps(rec))
    return d


@pytest.fixture()
def rt(tmp_path, monkeypatch):
    monkeypatch.delenv("AETHER_HYPERFRAMES_DIR", raising=False)
    monkeypatch.delenv("HYPERFRAMES_VERSION", raising=False)
    s = Settings()
    monkeypatch.setenv("AETHER_HYPERFRAMES_DIR", str(tmp_path / "tools" / "hyperframes" / VERSION))
    return s, _fake_install(tmp_path, s)


def test_lock_is_committed_complete_and_exact():
    s = Settings()
    pkg = json.loads((renderer.packaging_dir(s) / "package.json").read_text())
    lock = json.loads((renderer.packaging_dir(s) / "package-lock.json").read_text())
    assert pkg["dependencies"] == {"hyperframes": s.lock["hyperframes_cli"]}               # exact, no range
    assert lock["packages"][""]["dependencies"] == pkg["dependencies"] and lock["lockfileVersion"] == 3
    entries = {k: v for k, v in lock["packages"].items() if k}
    assert entries["node_modules/hyperframes"]["version"] == s.lock["hyperframes_cli"]
    assert all(v.get("integrity", "").startswith("sha512-") and v.get("resolved", "").startswith("https://registry.npmjs.org/")
               for v in entries.values()), "every package needs a registry URL and an integrity hash"
    for plat in ("@esbuild/linux-x64", "@esbuild/win32-x64", "@img/sharp-linux-x64", "@img/sharp-win32-x64"):
        assert f"node_modules/{plat}" in entries                                            # one lock for both CI OSes


def test_verified_install_is_ok_and_keyed(rt):
    s, d = rt
    ident = renderer.identity(s, full=True)
    assert ident["ok"], ident["problem"]
    k = renderer.key_inputs(ident)
    assert k["lock"] == renderer.lock_sha256(s) and len(k["cli"]) == 64 and len(k["browser_tree"]) == 64
    assert renderer.command(s)[1] == str(d / renderer.ENTRY)


@pytest.mark.parametrize("damage", ["cli_edit", "cli_extra", "browser_edit", "browser_missing", "stamp_missing", "lock_changed", "version"])
def test_drift_is_detected(rt, damage, monkeypatch):
    s, d = rt
    stamp = json.loads((d / renderer.STAMP).read_text())
    if damage == "cli_edit":
        (d / "node_modules" / "dep" / "index.js").write_text("module.exports = 2\n")
    elif damage == "cli_extra":
        (d / "node_modules" / "dep" / "evil.js").write_text("fetch('https://example.com')\n")
    elif damage == "browser_edit":
        (d / stamp["browser"]["root"] / "sub" / "lib.so").write_bytes(b"patched")
    elif damage == "browser_missing":
        (d / stamp["browser"]["path"]).unlink()
    elif damage == "stamp_missing":
        (d / renderer.STAMP).unlink()
    elif damage == "lock_changed":
        stamp["lock_sha256"] = "0" * 64
        (d / renderer.STAMP).write_text(json.dumps(stamp))
    elif damage == "version":
        monkeypatch.setenv("HYPERFRAMES_VERSION", "0.9.99")
    ident = renderer.identity(s, full=True)
    assert not ident["ok"] and ident["problem"]
    if damage in ("cli_edit", "cli_extra", "browser_edit"):
        assert renderer.identity(s, full=False)["ok"]          # only the full re-hash sees content drift
    p = Provenance.__new__(Provenance)
    p.s, p.mode, p.hyperframes, p.renderer = s, "strict", s.hyperframes_version, ident
    p.csb = {"commit": s.char_commit_pinned, "dirty": []}
    with pytest.raises(AetherError, match="renderer:"):
        p.check()


def test_chrome_runtime_log_is_not_drift_but_other_files_are(rt):
    """windows-2022 CI: chrome-headless-shell wrote debug.log next to its executable after provisioning."""
    s, d = rt
    broot = d / json.loads((d / renderer.STAMP).read_text())["browser"]["root"]
    (broot / "sub" / "debug.log").write_text("[1130/114900.123:ERROR:...]")
    assert renderer.identity(s, full=True)["ok"]
    (broot / "sub" / "evil.dll").write_bytes(b"x")
    ident = renderer.identity(s, full=True)
    assert not ident["ok"] and "added: ['sub/evil.dll']" in ident["problem"]


def test_render_env_pins_browser_and_private_cache(rt, tmp_path):
    s, d = rt
    env = renderer.render_env(s, {"PRODUCER_HEADLESS_SHELL_PATH": "/somewhere/else", "PATH": "x"}, tmp_path / "hfc")
    stamp = json.loads((d / renderer.STAMP).read_text())
    assert env["HYPERFRAMES_BROWSER_PATH"] == str(d / stamp["browser"]["path"])
    assert env["HYPERFRAMES_CACHE_DIR"] == str(tmp_path / "hfc") and "PRODUCER_HEADLESS_SHELL_PATH" not in env
    assert env["HYPERFRAMES_NO_TELEMETRY"] == "1"
    assert Path(env["CHROME_LOG_FILE"]).parent == tmp_path / "hfc"
    assert env["PRODUCER_BROWSER_GPU_MODE"] == "software"          # A7: reproducible capture is the default
    assert env["HF_STATIC_DEDUP"] == "false"                        # A7: costs more start-up than it saves
    assert renderer.render_env(s, {"HF_STATIC_DEDUP": "true"}, tmp_path / "h2")["HF_STATIC_DEDUP"] == "true"


def test_gpu_mode_is_opt_in_and_validated(rt, tmp_path):
    s, _ = rt
    assert renderer.render_env(s, {"PRODUCER_BROWSER_GPU_MODE": "hardware"}, tmp_path / "h")["PRODUCER_BROWSER_GPU_MODE"] == "hardware"
    assert renderer.gpu_mode({"PRODUCER_BROWSER_GPU_MODE": " Auto "}) == "auto"
    assert renderer.gpu_mode({"PRODUCER_BROWSER_GPU_MODE": ""}) == "software"
    with pytest.raises(AetherError, match="PRODUCER_BROWSER_GPU_MODE"):
        renderer.gpu_mode({"PRODUCER_BROWSER_GPU_MODE": "metal"})


def test_missing_runtime_never_falls_back_to_npx(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHER_HYPERFRAMES_DIR", str(tmp_path / "none"))
    s = Settings()
    assert "install-renderer" in renderer.identity(s)["problem"]
    with pytest.raises(AetherError, match="install-renderer"):
        renderer.command(s)


def test_failed_provisioning_keeps_the_working_install(rt, monkeypatch):
    s, d = rt
    before = renderer.tree_digest(d)

    def boom(cmd, **kw):
        raise AetherError("npm ci failed (exit 1): E404")

    monkeypatch.setattr(renderer, "_run", boom)
    monkeypatch.setattr(renderer, "_npm", lambda: "npm")
    with pytest.raises(AetherError, match="E404"):
        renderer.install(s, force=True, log=lambda *_: None)
    assert renderer.tree_digest(d) == before
    assert not [p for p in d.parent.iterdir() if ".partial-" in p.name]


def test_install_refuses_unpinned_version(monkeypatch, tmp_path):
    monkeypatch.setenv("AETHER_HYPERFRAMES_DIR", str(tmp_path / "x"))
    monkeypatch.setenv("HYPERFRAMES_VERSION", "0.9.99")
    with pytest.raises(AetherError, match="only the pinned"):
        renderer.install(Settings(), log=lambda *_: None)


def test_no_production_code_invokes_npx():
    src = Path(renderer.__file__).parent
    call = re.compile(r"""["']npx(\.cmd)?["']|\.npx\(""")
    offenders = [p.name for p in src.glob("*.py") if call.search(p.read_text(encoding="utf-8"))]
    assert offenders == []
