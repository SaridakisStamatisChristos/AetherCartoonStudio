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
$before = @{}; Get-Process | ForEach-Object { $before[$_.Id] = $true }
$outDir = if ($OutDir) { $OutDir } else { Join-Path $out ("offline-probe-" + (Get-Date -Format 'yyyyMMdd-HHmmss')) }
New-Item -ItemType Directory -Force (Split-Path -Parent $outDir) | Out-Null
$argv = @('-m', 'aethercartoon', 'produce', "`"$Screenplay`"", '--offline', '--force', '--out', "`"$outDir`"") + $(if ($DryRun) { @('--dry-run') } else { @() })
$job = Start-Process -FilePath $py -ArgumentList $argv `
  -NoNewWindow -PassThru -RedirectStandardOutput "$outDir.log" -RedirectStandardError "$outDir.err"
$null = $job.Handle   # PS 5.1: without a cached handle ExitCode is $null after exit
$seen = @{}; $udp = @{}; $watched = @{}; $cmdlines = @{}; $samples = 0
while (-not $job.HasExited) {
  # Exactly the job's descendant process tree (the user's own Chrome is never included).
  $all = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue
  $tree = @{ [int]$job.Id = $true }
  do {
    $grew = $false
    foreach ($p in $all) { if ($tree.ContainsKey([int]$p.ParentProcessId) -and -not $tree.ContainsKey([int]$p.ProcessId) -and -not $before.ContainsKey([int]$p.ProcessId)) { $tree[[int]$p.ProcessId] = $true; $grew = $true } }
  } while ($grew)
  foreach ($p in $all) {
    if ($tree.ContainsKey([int]$p.ProcessId)) {
      $watched[[int]$p.ProcessId] = $p.Name -replace '\.exe$', ''
      if (-not $cmdlines.ContainsKey([int]$p.ProcessId)) { $cmdlines[[int]$p.ProcessId] = ($p.CommandLine + '').Substring(0, [Math]::Min(220, ($p.CommandLine + '').Length)) }
    }
  }
  if ($watched.Count) {
    Get-NetTCPConnection -OwningProcess @($watched.Keys) -ErrorAction SilentlyContinue | ForEach-Object {
      $k = "$($watched[[int]$_.OwningProcess])[$($_.OwningProcess)] -> $($_.RemoteAddress):$($_.RemotePort)"
      if (-not $seen.ContainsKey($k)) { $seen[$k] = $_.State.ToString() }
    }
    Get-NetUDPEndpoint -OwningProcess @($watched.Keys) -ErrorAction SilentlyContinue | ForEach-Object {
      $udp["$($watched[[int]$_.OwningProcess])[$($_.OwningProcess)] udp $($_.LocalAddress):$($_.LocalPort)"] = "$($_.LocalAddress)"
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
