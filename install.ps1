<#
.SYNOPSIS
  One-command Windows installer for AetherCartoon Studio (run from the repository folder):
      powershell -ExecutionPolicy Bypass -File .\install.ps1

.DESCRIPTION
  Idempotent: every step checks first and only installs what is missing. It never resets, cleans or
  force-updates an existing checkout. Steps:
    1. Tools: Node.js 22+, Python 3.11, Git (+ sh.exe), Chrome   (checked; FFmpeg installed with winget if missing)
    2. character-skill-build fork, cloned to $CharRoot at the commit pinned in aether.lock.json (if absent)
    3. Python venv .venv with the pinned requirements.txt (kokoro-onnx, onnxruntime CPU, soundfile)
    4. Kokoro v1.0 model + voices into models\kokoro, verified against the SHA-256 in aether.lock.json
    5. Pinned HyperFrames CLI warmed into the npm cache (so --offline renders work later)
    6. aethercartoon doctor
  Optional: -WithHyperFramesSource also clones the HyperFrames fork and runs bun install / build (development only).
  Optional: -Rhubarb provisions the pinned Rhubarb Lip Sync (phoneme mouth cues; aether install-rhubarb: archive
            SHA-256 checked before extraction, runtime digest after). Production never downloads it.
#>
param(
  [string]$CharRoot = $(if ($env:AETHER_CHAR_ROOT) { $env:AETHER_CHAR_ROOT } else { Join-Path $HOME 'character-skill-build' }),
  [string]$HfRoot = $(Join-Path $HOME 'hyperframes'),
  [switch]$WithHyperFramesSource,
  [switch]$Rhubarb,
  [switch]$Dev
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$lock = Get-Content (Join-Path $root 'aether.lock.json') -Raw | ConvertFrom-Json
function Say($m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') }
function Need($cmd, $hint) { if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd not found. $hint" } }

Say 'Checking tools'
Refresh-Path
Need git 'Install Git for Windows: winget install --id Git.Git -e'
Need node 'Install Node.js 22 LTS: winget install --id OpenJS.NodeJS.LTS -e'
$nodeMajor = [int]((node --version).TrimStart('v').Split('.')[0])
if ($nodeMajor -lt 22) { throw "Node.js 22+ required (found $(node --version))" }
$python = $null
foreach ($c in @(@('py', '-3.11'), @('python'))) {
  try { $v = & $c[0] $c[1..9] --version 2>$null; if ($v -match '3\.11\.') { $python = $c; break } } catch {}
}
if (-not $python) { throw 'Python 3.11 required: winget install --id Python.Python.3.11 -e' }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Say 'Installing FFmpeg (winget Gyan.FFmpeg)'
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent
  Refresh-Path
}
Need ffmpeg 'FFmpeg install did not reach PATH; open a new terminal and rerun.'
$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) { Write-Warning 'Google Chrome not found: install it (scene timing uses headless Chrome) or set CHROME.' }
if (-not (Test-Path (Join-Path $env:ProgramFiles 'Git\bin\sh.exe'))) { Write-Warning 'Git sh.exe not found under Program Files\Git\bin (needed by tools/chrome.sh).' }

$csb = $lock.dependencies.'character-skill-build'
if (Test-Path (Join-Path $CharRoot 'tools\scene.py')) {
  $head = git -C $CharRoot rev-parse HEAD
  Say "character-skill-build present at $CharRoot ($($head.Substring(0,12)))"
  if ($head -ne $csb.commit) { Write-Warning "it is not at the pinned commit $($csb.commit.Substring(0,12)); left unchanged (renders are keyed by the actual commit)" }
} else {
  Say "Cloning character-skill-build fork -> $CharRoot"
  git clone $csb.origin $CharRoot
  git -C $CharRoot remote add upstream $csb.upstream
  git -C $CharRoot -c advice.detachedHead=false checkout $csb.commit
}

$venvPy = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { Say 'Creating .venv'; & $python[0] $python[1..9] -m venv (Join-Path $root '.venv') }
Say 'Installing pinned Python requirements'
& $venvPy -m pip install -q --upgrade pip
& $venvPy -m pip install -q -r (Join-Path $root 'requirements.txt')
if ($Dev) { & $venvPy -m pip install -q -r (Join-Path $root 'requirements-dev.txt') }
& $venvPy -m pip check

$models = Join-Path $root 'models\kokoro'
New-Item -ItemType Directory -Force $models | Out-Null
foreach ($spec in @($lock.kokoro.model, $lock.kokoro.voices)) {
  $dst = Join-Path $models $spec.file
  $ok = (Test-Path $dst) -and ((Get-FileHash $dst -Algorithm SHA256).Hash.ToLower() -eq $spec.sha256)
  if (-not $ok) {
    Say "Downloading $($spec.file) ($([math]::Round($spec.bytes / 1MB)) MB)"
    curl.exe --fail --location --silent --show-error --output "$dst.part" $spec.url
    if ($LASTEXITCODE -ne 0) { throw "download failed: $($spec.url)" }
    $hash = (Get-FileHash "$dst.part" -Algorithm SHA256).Hash.ToLower()
    if ($hash -ne $spec.sha256) { Remove-Item "$dst.part"; throw "SHA-256 mismatch for $($spec.file): $hash" }
    Move-Item -Force "$dst.part" $dst
  }
  Say "$($spec.file) verified"
}

Say "Warming hyperframes@$($lock.hyperframes_cli) in the npm cache"
$env:HYPERFRAMES_NO_TELEMETRY = '1'; $env:DO_NOT_TRACK = '1'
npx.cmd --yes "hyperframes@$($lock.hyperframes_cli)" --version | Out-Host

if ($WithHyperFramesSource) {
  $hf = $lock.dependencies.hyperframes
  if (-not (Test-Path (Join-Path $HfRoot 'package.json'))) {
    Say "Cloning HyperFrames fork -> $HfRoot"
    git clone --filter=blob:none $hf.origin $HfRoot
    git -C $HfRoot remote add upstream $hf.upstream
  }
  if (-not (Get-Command bun -ErrorAction SilentlyContinue)) { winget install --id Oven-sh.Bun -e --accept-source-agreements --accept-package-agreements --silent; Refresh-Path }
  Push-Location $HfRoot
  try { bun install --frozen-lockfile; bun run build } finally { Pop-Location }
}

if ($Rhubarb) {
  Say "Rhubarb Lip Sync $($lock.rhubarb.version) (pinned, checksum-verified)"
  & $venvPy -m aethercartoon install-rhubarb
  if ($LASTEXITCODE -ne 0) { throw 'install-rhubarb failed (see above)' }
}

Say 'Doctor'
$env:AETHER_CHAR_ROOT = $CharRoot
& $venvPy -m aethercartoon doctor
if ($LASTEXITCODE -ne 0) { throw 'doctor reported a failure (see above)' }
Say 'Installed. Make a film:  .\aether.ps1 produce examples\films\a-day-out.screenplay.json'
