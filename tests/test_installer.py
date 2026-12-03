"""A6: the installers stop at the FIRST failing native command and name it (PowerShell does not stop on a native
exit code under $ErrorActionPreference='Stop'; v0.1 install.ps1 ignored failed git/pip/npx/bun). Run in a sandbox whose
path has spaces and non-ASCII characters. Network-free: the failure is forced before any download."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _sandbox(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "sp ace Ωμέγα ü" / "repo"
    repo.mkdir(parents=True)
    for f in ("install.ps1", "aether.lock.json", "requirements.txt", "requirements-dev.txt"):
        shutil.copyfile(ROOT / f, repo / f)
    (repo / "scripts").mkdir()
    if (ROOT / "scripts" / "provision-linux.sh").is_file():
        shutil.copyfile(ROOT / "scripts" / "provision-linux.sh", repo / "scripts" / "provision-linux.sh")
    # A clone target that already exists and is not empty: `git clone` exits 128.
    char_root = tmp_path / "char root ü"
    char_root.mkdir()
    (char_root / "not-a-repo.txt").write_text("x")
    return repo, char_root


@pytest.mark.skipif(sys.platform != "win32", reason="install.ps1 is the Windows installer")
def test_install_ps1_stops_at_first_failing_native_command(tmp_path):
    repo, char_root = _sandbox(tmp_path)
    # Stand-in venv python that fails every call (an .exe is required by `& $venvPy`): if the installer ignored the
    # clone failure it would go on to "install" requirements with it.
    (repo / ".venv" / "Scripts").mkdir(parents=True)
    shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", repo / ".venv" / "Scripts" / "python.exe")
    models = repo / "models" / "kokoro"
    models.mkdir(parents=True)
    for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):          # no 350 MB download if it got that far
        src = ROOT / "models" / "kokoro" / f
        if src.is_file():
            os.link(src, models / f)
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(repo / "install.ps1"),
                        "-CharRoot", str(char_root)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    out = p.stdout + p.stderr
    assert p.returncode != 0, out[-3000:]
    assert "git clone" in out and "128" in out, f"failure must name the command and its exit code:\n{out[-3000:]}"
    assert "Installing pinned Python requirements" not in out, f"installer continued after a failed git clone:\n{out[-3000:]}"


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="POSIX provisioning script")
def test_provision_linux_stops_at_first_failing_native_command(tmp_path):
    repo, char_root = _sandbox(tmp_path)
    env = dict(os.environ, AETHER_CHAR_ROOT=str(char_root), PYTHON=sys.executable)
    p = subprocess.run(["bash", str(repo / "scripts" / "provision-linux.sh")], cwd=repo, env=env, capture_output=True, text=True, timeout=600)
    out = p.stdout + p.stderr
    assert p.returncode != 0, out[-3000:]
    assert not (repo / ".venv").exists(), f"provisioning continued after a failed git clone:\n{out[-3000:]}"


def _checkout_source(tmp_path):
    source = tmp_path / "fixture origin ü"
    source.mkdir()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args], text=True, encoding="utf-8").strip()
    git("init", "-b", "main")
    git("config", "core.autocrlf", "false")
    git("config", "user.name", "Checkout fixture")
    git("config", "user.email", "fixture@example.invalid")
    (source / "tools").mkdir()
    (source / "tools" / "scene.py").write_bytes(b"# Synthetic compiler fixture\n")
    (source / "vendor").mkdir()
    literal = b"// Synthetic vendor fixture; preserve these LF bytes\nconst fixture = 1;\n"
    (source / "vendor" / "gsap-3.15.1.min.js").write_bytes(literal)
    git("add", ".")
    git("commit", "-m", "baseline without byte attributes")
    base = git("rev-parse", "HEAD")
    git("checkout", "-b", "candidate")
    (source / ".gitattributes").write_bytes(b"/vendor/** -text\n")
    git("add", ".gitattributes")
    git("commit", "-m", "pin literal vendor bytes")
    pin = git("rev-parse", "HEAD")
    git("checkout", "main")
    return source, base, pin, literal


@pytest.mark.skipif(sys.platform != "win32", reason="Windows installer checkout regression")
@pytest.mark.parametrize("existing", [False, True])
def test_install_ps1_preserves_literal_pinned_checkout_and_existing_files(tmp_path, existing):
    """Use the real installer and Git, with a local origin and no downloads.

    The default branch lacks attributes. Checking it out before the candidate
    under autocrlf=true converts the unchanged vendor blob and leaves it dirty
    when the candidate adds -text. Existing user edits must stay untouched.
    """
    import json
    repo, _ = _sandbox(tmp_path)
    source, base, pin, literal = _checkout_source(tmp_path)
    char_root = tmp_path / "new checkout ü"
    lock_file = repo / "aether.lock.json"
    lock = json.loads(lock_file.read_text(encoding="utf-8"))
    lock["dependencies"]["character-skill-build"].update(origin=str(source), upstream=str(source), commit=pin)
    lock_file.write_text(json.dumps(lock), encoding="utf-8")
    (repo / ".venv" / "Scripts").mkdir(parents=True)
    shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", repo / ".venv" / "Scripts" / "python.exe")
    env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.autocrlf", GIT_CONFIG_VALUE_0="true")
    if existing:
        subprocess.run(["git", "clone", str(source), str(char_root)], env=env, check=True, capture_output=True)
        vendor = char_root / "vendor" / "gsap-3.15.1.min.js"
        vendor.write_bytes(literal + b"// user-owned edit\n")
        before = vendor.read_bytes()
    result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(repo / "install.ps1"),
                             "-CharRoot", str(char_root)], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    out = result.stdout + result.stderr
    assert result.returncode != 0 and "pip install" in out, out[-3000:]  # intentional stop before provisioning
    head = subprocess.check_output(["git", "-C", str(char_root), "rev-parse", "HEAD"], env=env, text=True).strip()
    vendor = char_root / "vendor" / "gsap-3.15.1.min.js"
    if existing:
        assert head == base and vendor.read_bytes() == before
        assert "left unchanged" in out
    else:
        assert head == pin
        assert vendor.read_bytes() == literal
        status = subprocess.check_output(["git", "-C", str(char_root), "status", "--porcelain"], env=env, text=True)
        assert not status.strip(), status
