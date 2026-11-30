"""The Windows compatibility shim: select() on pipes, PATHEXT resolution and Rhubarb short paths in subprocess."""
import json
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


# NEW-A5-01 (A5): Rhubarb.exe cannot open paths >= 260 characters
def test_shim_gives_rhubarb_a_short_copy_of_long_paths(tmp_path):
    deep = tmp_path / ("d" * 120) / ("e" * 120)
    deep.mkdir(parents=True)
    long_wav, short_wav = deep / "voice.wav", tmp_path / "s.wav"
    long_wav.write_bytes(b"RIFF long")
    short_wav.write_bytes(b"RIFF short")
    assert len(str(long_wav)) >= 260
    code = ("import json, sys, sitecustomize as s\n"
            "a = s._rhubarb_short_args(['rhubarb.exe', '-f', 'json', sys.argv[1], sys.argv[2], 'C:/no/such/' + 'x' * 250])\n"
            "print(json.dumps([a, open(a[3], 'rb').read().decode()]))\n")
    env = dict(os.environ, PYTHONPATH=str(ROOT / "compat" / "win"))
    out = subprocess.run([sys.executable, "-c", code, str(long_wav), str(short_wav)], capture_output=True, text=True, env=env, timeout=60)
    args, content = json.loads(out.stdout)
    assert args[:3] == ["rhubarb.exe", "-f", "json"] and len(args[3]) < 200 and content == "RIFF long"
    assert args[4] == str(short_wav) and args[5].startswith("C:/no/such/")            # short / non-file args unchanged
    assert not Path(args[3]).exists()                                                  # removed when that process exited
