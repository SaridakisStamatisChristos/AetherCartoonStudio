<#
.SYNOPSIS
  Socket attribution for scripts/offline_probe.ps1 (A9 / NEW-A9-01), dot-sourced; pure functions over snapshots so
  they are unit-tested with synthetic data (tests/test_offline_attrib.py).

  A9 / NEW-A9-01: the A6 probe remembered every PID it had ever seen in the job's tree and queried sockets for all of
  them on every later sample. Windows reuses PIDs, so after a pipeline process (e.g. ffmpeg) exited, an unrelated
  process that got its PID was reported under the old name (main CI on c86acfa: "ffmpeg[4084] -> 34.54.185.247:443"
  plus a wildcard UDP socket). Now each sample attributes sockets only to processes that are live members of the
  tree in THAT sample, identified by PID + creation time, and a connection is reported only if the owning process
  still has the same identity right after the socket query.
#>

function Get-JobTree {
  # Live descendants of $Root (inclusive) in one Win32_Process snapshot, excluding PIDs alive before the probe started
  # ($Before) unless that PID now belongs to a process created later. Returns @{ pid = @{ name; created; cmd } }.
  param([object[]]$All, [int]$Root, [hashtable]$Before)
  $byPid = @{}
  foreach ($p in $All) { $byPid[[int]$p.ProcessId] = $p }
  $tree = @{}
  if ($byPid.ContainsKey($Root)) { $tree[$Root] = $true }
  do {
    $grew = $false
    foreach ($p in $All) {
      $id = [int]$p.ProcessId
      if ($tree.ContainsKey($id) -or -not $tree.ContainsKey([int]$p.ParentProcessId)) { continue }
      if ($Before.ContainsKey($id) -and "$($Before[$id])" -eq "$($p.CreationDate)") { continue }
      # A child must be younger than its parent: a stale ParentProcessId pointing at a reused PID is not a child.
      $parent = $byPid[[int]$p.ParentProcessId]
      if ($parent.CreationDate -and $p.CreationDate -and $p.CreationDate -lt $parent.CreationDate) { continue }
      $tree[$id] = $true; $grew = $true
    }
  } while ($grew)
  $out = @{}
  foreach ($id in $tree.Keys) {
    $p = $byPid[$id]
    $cmd = $p.CommandLine + ''
    $out[$id] = @{ name = ($p.Name -replace '\.exe$', ''); created = "$($p.CreationDate)"; cmd = $cmd.Substring(0, [Math]::Min(220, $cmd.Length)) }
  }
  return $out
}

function Select-TreeSockets {
  # Sockets (TCP connections or UDP endpoints, objects with OwningProcess) owned by a live tree member of THIS sample,
  # kept only if the owner's identity (creation time) is unchanged in $After (a Win32_Process snapshot taken after the
  # socket query); otherwise the PID was reused between the two snapshots and the socket is not attributed.
  param([hashtable]$Tree, [object[]]$Sockets, [object[]]$After)
  $now = @{}
  foreach ($p in $After) { $now[[int]$p.ProcessId] = "$($p.CreationDate)" }
  foreach ($s in $Sockets) {
    $id = [int]$s.OwningProcess
    if (-not $Tree.ContainsKey($id)) { continue }
    if ($now[$id] -ne $Tree[$id].created) { continue }
    [pscustomobject]@{ Name = $Tree[$id].name; Pid = $id; Socket = $s }
  }
}
