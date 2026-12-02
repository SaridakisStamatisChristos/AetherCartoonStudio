<#
.SYNOPSIS
  MONITORING, not isolation (A6): run a production with --offline (fresh render) and sample, every 250 ms, the TCP
  connections and UDP endpoints of the job's process tree (python, node, chrome-headless-shell, ffmpeg). Reports any
  non-loopback TCP peer and any UDP socket bound to a specific non-loopback address (a connected/sending socket);
  wildcard UDP bindings are listed for information. Sampling can miss short-lived sockets, and DNS lookups made by the
  Windows DNS Client service on a process's behalf are not attributable: this does NOT prove isolation.
      .\scripts\offline_probe.ps1 [-Screenplay examples\films\hello.screenplay.json] [-OutDir DIR] [-Report FILE]
  Only processes started after the probe begins are watched; the user's own Chrome windows are ignored.
  Exit: 0 clean, 1 production failed, 2 non-loopback traffic observed.
#>
param([string]$Screenplay = 'examples\films\hello.screenplay.json', [string]$Report = 'reports\offline-probe.json', [string]$OutDir = '', [switch]$DryRun)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env.ps1')
Set-Location $workspace
. (Join-Path $PSScriptRoot 'offline_attrib.ps1')
$before = @{}; Get-CimInstance Win32_Process | ForEach-Object { $before[[int]$_.ProcessId] = "$($_.CreationDate)" }
$outDir = if ($OutDir) { $OutDir } else { Join-Path $out ("offline-probe-" + (Get-Date -Format 'yyyyMMdd-HHmmss')) }
New-Item -ItemType Directory -Force (Split-Path -Parent $outDir) | Out-Null
$argv = @('-m', 'aethercartoon', 'produce', "`"$Screenplay`"", '--offline', '--force', '--out', "`"$outDir`"") + $(if ($DryRun) { @('--dry-run') } else { @() })
$job = Start-Process -FilePath $py -ArgumentList $argv `
  -NoNewWindow -PassThru -RedirectStandardOutput "$outDir.log" -RedirectStandardError "$outDir.err"
$null = $job.Handle   # PS 5.1: without a cached handle ExitCode is $null after exit
$seen = @{}; $udp = @{}; $watched = @{}; $cmdlines = @{}; $samples = 0
while (-not $job.HasExited) {
  # Exactly the job's LIVE descendant process tree in this sample (the user's own Chrome is never included). A9 /
  # NEW-A9-01: sockets are attributed only to live tree members whose identity (PID + creation time) still holds after
  # the socket query, never to a PID remembered from an earlier sample (Windows reuses PIDs).
  $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
  $tree = Get-JobTree -All $all -Root ([int]$job.Id) -Before $before
  foreach ($id in $tree.Keys) {
    $wk = "$id|$($tree[$id].created)"
    if (-not $watched.ContainsKey($wk)) { $cmdlines[[int]$id] = $tree[$id].cmd }
    $watched[$wk] = $tree[$id].name
  }
  if ($tree.Count) {
    $tcp = @(Get-NetTCPConnection -OwningProcess @($tree.Keys) -ErrorAction SilentlyContinue)
    $ue = @(Get-NetUDPEndpoint -OwningProcess @($tree.Keys) -ErrorAction SilentlyContinue)
    $after = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    Select-TreeSockets -Tree $tree -Sockets $tcp -After $after | ForEach-Object {
      $k = "$($_.Name)[$($_.Pid)] -> $($_.Socket.RemoteAddress):$($_.Socket.RemotePort)"
      if (-not $seen.ContainsKey($k)) { $seen[$k] = $_.Socket.State.ToString() }
    }
    Select-TreeSockets -Tree $tree -Sockets $ue -After $after | ForEach-Object {
      $udp["$($_.Name)[$($_.Pid)] udp $($_.Socket.LocalAddress):$($_.Socket.LocalPort)"] = "$($_.Socket.LocalAddress)"
    }
  }
  $samples++
  Start-Sleep -Milliseconds 250
}
$job.WaitForExit()
$loop = '^(127\.|::1$|0\.0\.0\.0$|::$)'
$external = @($seen.Keys | Where-Object { ($_ -split ' -> ')[1] -replace ':\d+$', '' -notmatch $loop })
$udpWild = @($udp.Keys | Where-Object { $udp[$_] -in @('0.0.0.0', '::') })
$udpNonlocal = @($udp.Keys | Where-Object { $udp[$_] -notmatch $loop })
$result = [ordered]@{
  kind = 'monitoring (no OS boundary): sampled sockets; DNS via the DNS Client service not attributable'
  screenplay = $Screenplay; exit_code = $job.ExitCode; output = $outDir; samples = $samples
  processes_watched = @($watched.Values | Sort-Object -Unique); connections_seen = $seen.Count
  loopback_only = ($external.Count -eq 0); external = $external
  udp_endpoints = $udp.Count; udp_nonlocal = $udpNonlocal; udp_wildcard = $udpWild
  external_processes = @($external | ForEach-Object { if ($_ -match '\[(\d+)\]') { "$($Matches[1]): $($cmdlines[[int]$Matches[1]])" } } | Sort-Object -Unique)
}
$reportPath = if ([IO.Path]::IsPathRooted($Report)) { $Report } else { Join-Path $workspace $Report }
New-Item -ItemType Directory -Force (Split-Path -Parent $reportPath) | Out-Null
$result | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 $reportPath
$result | ConvertTo-Json -Depth 4
Get-Content "$outDir.log" -Tail 14
if ($job.ExitCode -ne 0) { Get-Content "$outDir.err" -Tail 10; exit 1 }
if ($external.Count -or $udpNonlocal.Count) { exit 2 }
