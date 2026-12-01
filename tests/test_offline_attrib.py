"""A9 / NEW-A9-01: socket attribution of the Windows offline monitor (scripts/offline_attrib.ps1) on synthetic
process/socket snapshots. Main CI on c86acfa reported "ffmpeg[4084] -> 34.54.185.247:443": the A6 probe queried sockets
for every PID it had ever seen in the job tree, so a PID reused by an unrelated process after the pipeline's ffmpeg
exited was reported under ffmpeg's name. The functions are pure PowerShell, so this runs on Windows PowerShell 5.1 and
on pwsh (Linux CI)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PS = shutil.which("powershell.exe") or shutil.which("pwsh")

PRELUDE = r"""
$ErrorActionPreference = 'Stop'
. '%s'
function P($id, $parent, $name, $t) { [pscustomobject]@{ ProcessId = $id; ParentProcessId = $parent; Name = $name; CreationDate = [datetime]$t; CommandLine = "$name.exe args" } }
function S($id, $addr) { [pscustomobject]@{ OwningProcess = $id; RemoteAddress = $addr; RemotePort = 443; LocalAddress = $addr; LocalPort = 5000; State = 'Established' } }
function Names($sel) { (@($sel | Where-Object { $_ } | ForEach-Object { "$($_.Name)[$($_.Pid)]" }) | Sort-Object) -join ',' }
function Ids($t) { (@($t.Keys) | Sort-Object) -join ',' }
""" % str(ROOT / "scripts" / "offline_attrib.ps1").replace("'", "''")


def run_ps(body: str) -> dict:
    if PS is None:
        pytest.fail("no PowerShell (powershell.exe or pwsh) on PATH: the offline monitor's attribution cannot be tested")
    p = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", PRELUDE + body + "\n$r | ConvertTo-Json -Depth 4 -Compress"],
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(p.stdout)


def test_exited_pid_reused_by_unrelated_process_is_not_attributed():
    r = run_ps(r"""
$before = @{ 4 = "$([datetime]'2026-01-01')" }
$root = P 100 1 'python.exe' '2026-12-01T10:00:00'
# sample 1: ffmpeg (PID 4084) is a live child of the job
$s1 = @($root, (P 4084 100 'ffmpeg.exe' '2026-12-01T10:00:05'))
$t1 = Get-JobTree -All $s1 -Root 100 -Before $before
# sample 2: ffmpeg exited; Windows gave PID 4084 to an unrelated service (parent 4, created later) that talks to the internet
$s2 = @($root, (P 4084 4 'svchost.exe' '2026-12-01T10:01:00'))
$t2 = Get-JobTree -All $s2 -Root 100 -Before $before
$r = @{ t1 = Ids $t1; t2 = Ids $t2
        sel = Names (Select-TreeSockets -Tree $t2 -Sockets @((S 4084 '34.54.185.247')) -After $s2) }
""")
    assert r["t1"] == "100,4084"
    assert r["t2"] == "100"
    assert r["sel"] == ""


def test_pid_reused_between_tree_snapshot_and_socket_query_is_not_attributed():
    r = run_ps(r"""
$s1 = @((P 100 1 'python.exe' '2026-12-01T10:00:00'), (P 4084 100 'ffmpeg.exe' '2026-12-01T10:00:05'))
$t = Get-JobTree -All $s1 -Root 100 -Before @{}
$after = @((P 100 1 'python.exe' '2026-12-01T10:00:00'), (P 4084 4 'svchost.exe' '2026-12-01T10:00:06'))
$r = @{ sel = Names (Select-TreeSockets -Tree $t -Sockets @((S 4084 '34.54.185.247')) -After $after) }
""")
    assert r["sel"] == ""


def test_live_child_with_external_connection_is_still_detected():
    """Positive control: the repair must not hide real egress by the job's own processes (any depth)."""
    r = run_ps(r"""
$s = @((P 100 1 'python.exe' '2026-12-01T10:00:00'), (P 200 100 'node.exe' '2026-12-01T10:00:01'),
       (P 300 200 'chrome-headless-shell.exe' '2026-12-01T10:00:02'), (P 900 4 'svchost.exe' '2026-12-01T09:00:00'))
$t = Get-JobTree -All $s -Root 100 -Before @{ 900 = "$([datetime]'2026-12-01T09:00:00')" }
$r = @{ tree = Ids $t; name = $t[300].name
        sel = Names (Select-TreeSockets -Tree $t -Sockets @((S 300 '8.8.8.8'), (S 900 '1.1.1.1'), (S 200 '127.0.0.1')) -After $s) }
""")
    assert r["tree"] == "100,200,300"
    assert r["name"] == "chrome-headless-shell"
    assert r["sel"] == "chrome-headless-shell[300],node[200]"


def test_preexisting_processes_and_stale_parent_ids():
    r = run_ps(r"""
$before = @{ 500 = "$([datetime]'2026-12-01T09:00:00')"; 600 = "$([datetime]'2026-12-01T09:00:00')" }
$s = @((P 100 1 'python.exe' '2026-12-01T10:00:00'),
       (P 500 100 'chrome.exe' '2026-12-01T09:00:00'),     # alive before the probe (user's Chrome): never watched
       (P 600 100 'ffmpeg.exe' '2026-12-01T10:00:03'),     # PID existed before the probe but is now a new job child
       (P 700 100 'old.exe' '2026-12-01T09:30:00'))        # older than the job root: its parent PID was reused, not a child
$t = Get-JobTree -All $s -Root 100 -Before $before
$r = @{ tree = Ids $t }
""")
    assert r["tree"] == "100,600"


def test_probe_script_uses_live_attribution():
    """The probe must call the tested functions instead of a remembered PID set (static guard)."""
    src = (ROOT / "scripts" / "offline_probe.ps1").read_text(encoding="utf-8")
    assert "offline_attrib.ps1" in src and "Get-JobTree" in src and src.count("Select-TreeSockets") == 2
    assert "-OwningProcess @($watched.Keys)" not in src
