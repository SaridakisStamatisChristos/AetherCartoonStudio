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
