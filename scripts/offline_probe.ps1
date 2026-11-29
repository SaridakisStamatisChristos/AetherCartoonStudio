<#
.SYNOPSIS
  Run a production with --offline (fresh render) and record every TCP connection the pipeline's
  processes open (headless Chrome, node/npx, python, ffmpeg). Reports any non-loopback endpoint.
      .\scripts\offline_probe.ps1 [-Screenplay examples\films\hello.screenplay.json]
  Only processes started after the probe begins are watched; the user's own Chrome windows are ignored.
#>
param([string]$Screenplay = 'examples\films\hello.screenplay.json', [string]$Report = 'reports\offline-probe.json', [switch]$DryRun)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env.ps1')
Set-Location $workspace
$before = @{}; Get-Process | ForEach-Object { $before[$_.Id] = $true }
$outDir = Join-Path $out ("offline-probe-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$argv = @('-m', 'aethercartoon', 'produce', $Screenplay, '--offline', '--force', '--out', $outDir) + $(if ($DryRun) { @('--dry-run') } else { @() })
$job = Start-Process -FilePath $py -ArgumentList $argv `
  -NoNewWindow -PassThru -RedirectStandardOutput "$outDir.log" -RedirectStandardError "$outDir.err"
$seen = @{}; $watched = @{}; $cmdlines = @{}; $samples = 0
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
  }
  $samples++
  Start-Sleep -Milliseconds 250
}
$job.WaitForExit()
$loop = '^(127\.|::1$|0\.0\.0\.0$|::$)'
$external = @($seen.Keys | Where-Object { ($_ -split ' -> ')[1] -replace ':\d+$', '' -notmatch $loop })
$result = [ordered]@{
  screenplay = $Screenplay; exit_code = $job.ExitCode; output = $outDir; samples = $samples
  processes_watched = @($watched.Values | Sort-Object -Unique); connections_seen = $seen.Count
  loopback_only = ($external.Count -eq 0); external = $external
  external_processes = @($external | ForEach-Object { if ($_ -match '\[(\d+)\]') { "$($Matches[1]): $($cmdlines[[int]$Matches[1]])" } } | Sort-Object -Unique)
}
$result | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 (Join-Path $workspace $Report)
$result | ConvertTo-Json -Depth 4
Get-Content "$outDir.log" -Tail 14
if ($job.ExitCode -ne 0) { Get-Content "$outDir.err" -Tail 10; exit 1 }
if ($external.Count) { exit 2 }
