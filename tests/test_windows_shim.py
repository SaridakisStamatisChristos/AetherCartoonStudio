"""The Windows compatibility shim: select() on pipes and PATHEXT resolution in subprocess."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only shim")


def _run(code: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "compat" / "win"))
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)


def test_select_on_pipe():
    code = (
        "import subprocess, select, sys, os\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import sys,time; sys.stderr.write(\"ready\\\\n\"); sys.stderr.flush(); time.sleep(0.5)'], stderr=subprocess.PIPE)\n"
        "r = select.select([p.stderr], [], [], 10)[0]\n"
        "print('READY' if r and os.read(p.stderr.fileno(), 100).startswith(b'ready') else 'NOT')\n"
        "p.wait()\n"
    )
    out = _run(code)
    assert out.stdout.strip() == "READY", out.stderr


def test_select_timeout_on_idle_pipe():
    code = (
        "import subprocess, select, sys, time\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2)'], stderr=subprocess.PIPE)\n"
        "t = time.time(); r = select.select([p.stderr], [], [], 0.3)[0]\n"
        "print('TIMEOUT' if not r and 0.25 < time.time() - t < 1.5 else 'BAD')\n"
        "p.kill()\n"
    )
    assert _run(code).stdout.strip() == "TIMEOUT"


def test_bare_npx_resolves():
    out = _run("import subprocess; print(subprocess.run(['npx', '--version'], capture_output=True, text=True).returncode)")
    assert out.stdout.strip() == "0", out.stderr


def test_offline_browser_gets_dead_proxy():
    chrome = next((p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if os.path.isfile(p)), None)
    if not chrome:
        pytest.skip("Chrome not installed")
    code = (
        "import subprocess, tempfile\n"
        f"p = subprocess.Popen([r'{chrome}', '--headless=new', '--user-data-dir=' + tempfile.mkdtemp(), 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "print('--proxy-server=http://127.0.0.1:9' in p.args and '--disable-background-networking' in p.args)\n"
        "p.kill()\n"
    )
    env = dict(os.environ, PYTHONPATH=str(ROOT / "compat" / "win"), AETHER_OFFLINE="1")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    assert out.stdout.strip() == "True", out.stderr
