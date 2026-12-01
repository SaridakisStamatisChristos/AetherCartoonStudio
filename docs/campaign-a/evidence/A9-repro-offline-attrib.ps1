# A9 / NEW-A9-01 reproducer: the A6 offline_probe.ps1 sampling logic (copied verbatim from c86acfa, with the CIM and
# socket cmdlets replaced by two synthetic snapshots) attributes a socket of an unrelated process to "ffmpeg" once
# ffmpeg has exited and Windows has reused its PID. Expected output: "A6 logic reports: ffmpeg[4084] -> 34.54.185.247:443".
# usage: powershell -NoProfile -ExecutionPolicy Bypass -File A9-repro-offline-attrib.ps1
function P($id, $parent, $name) { [pscustomobject]@{ ProcessId = $id; ParentProcessId = $parent; Name = $name; CommandLine = '' } }
$snapshots = @(
  @((P 100 1 'python.exe'), (P 4084 100 'ffmpeg.exe')),     # sample 1: ffmpeg is a child of the job
  @((P 100 1 'python.exe'), (P 4084 4 'svchost.exe'))       # sample 2: ffmpeg exited, PID 4084 reused by a service
)
$sockets = @{ 1 = @([pscustomobject]@{ OwningProcess = 4084; RemoteAddress = '34.54.185.247'; RemotePort = 443; State = 'Established' }) }
$before = @{}; $jobId = 100
$seen = @{}; $watched = @{}
for ($i = 0; $i -lt $snapshots.Count; $i++) {
  $all = $snapshots[$i]
  $tree = @{ [int]$jobId = $true }
  do {
    $grew = $false
    foreach ($p in $all) { if ($tree.ContainsKey([int]$p.ParentProcessId) -and -not $tree.ContainsKey([int]$p.ProcessId) -and -not $before.ContainsKey([int]$p.ProcessId)) { $tree[[int]$p.ProcessId] = $true; $grew = $true } }
  } while ($grew)
  foreach ($p in $all) { if ($tree.ContainsKey([int]$p.ProcessId)) { $watched[[int]$p.ProcessId] = $p.Name -replace '\.exe$', '' } }
  # Get-NetTCPConnection -OwningProcess @($watched.Keys): every PID ever watched, alive in the tree or not
  @($sockets[$i]) | Where-Object { $_ -and $watched.ContainsKey([int]$_.OwningProcess) } | ForEach-Object {
    $k = "$($watched[[int]$_.OwningProcess])[$($_.OwningProcess)] -> $($_.RemoteAddress):$($_.RemotePort)"
    if (-not $seen.ContainsKey($k)) { $seen[$k] = $_.State }
  }
}
"A6 logic reports: " + ((@($seen.Keys) | Sort-Object) -join ', ')
