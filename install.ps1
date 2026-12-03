<#
.SYNOPSIS
  One-command Windows installer for AetherCartoon Studio (run from the repository folder):
      powershell -ExecutionPolicy Bypass -File .\install.ps1

.DESCRIPTION
  Idempotent: every step checks first and only installs what is missing. It never resets, cleans or
  force-updates an existing checkout. Steps:
    1. Tools: Node.js 22+, Python 3.11, Git (+ sh.exe), Chrome   (checked, never replaced)
    2. character-skill-build fork, cloned to $CharRoot at the commit pinned in aether.lock.json (if absent)
    3. Python venv .venv with the pinned requirements.txt (kokoro-onnx, onnxruntime CPU, soundfile)
    3b. Pinned FFmpeg into toolsfmpeg\<ver>-windows-x64 (archive SHA-256 checked before extracting; used PATH-first)
    4. Kokoro v1.0 model + voices into models\kokoro, verified against the SHA-256 in aether.lock.json
    5. Locked HyperFrames runtime: aether install-renderer (npm ci from packaging/hyperframes/package-lock.json into
       tools\hyperframes\<ver>, plus its pinned chrome-headless-shell; digests stamped). Production never uses npx.
    6. aethercartoon doctor
  Every native command is checked: the installer stops at the first failure and names the command and exit code.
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
# PowerShell does not stop on a native command's exit code, even with $ErrorActionPreference = 'Stop' (A6):
# run every native command through Invoke-Checked so the first failure stops the install with its name and code.
function Invoke-Checked {
  param([Parameter(Mandatory)][string]$What, [Parameter(Mandatory)][scriptblock]$Command)
  $global:LASTEXITCODE = 0
  & $Command
  if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

Say 'Checking tools'
Refresh-Path
Need git 'Install Git for Windows: winget install --id Git.Git -e'
Need node 'Install Node.js 22 LTS: winget install --id OpenJS.NodeJS.LTS -e'
$nodeMajor = [int]((Invoke-Checked 'node --version' { node --version }).TrimStart('v').Split('.')[0])
if ($nodeMajor -lt 22) { throw "Node.js 22+ required (found $(node --version))" }
$python = $null
foreach ($c in @(@('py', '-3.11'), @('python'))) {
  try { $v = & $c[0] $c[1..9] --version 2>$null; if ($v -match '3\.11\.') { $python = $c; break } } catch {}
}
if (-not $python) { throw 'Python 3.11 required: winget install --id Python.Python.3.11 -e' }
$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) { Write-Warning 'Google Chrome not found: install it (scene timing uses headless Chrome) or set CHROME.' }
if (-not (Test-Path (Join-Path $env:ProgramFiles 'Git\bin\sh.exe'))) { Write-Warning 'Git sh.exe not found under Program Files\Git\bin (needed by tools/chrome.sh).' }

$csb = $lock.dependencies.'character-skill-build'
if (Test-Path (Join-Path $CharRoot 'tools\scene.py')) {
  $head = Invoke-Checked "git rev-parse HEAD ($CharRoot)" { git -C $CharRoot rev-parse HEAD }
  Say "character-skill-build present at $CharRoot ($($head.Substring(0,12)))"
  if ($head -ne $csb.commit) { Write-Warning "it is not at the pinned commit $($csb.commit.Substring(0,12)); left unchanged (renders are keyed by the actual commit)" }
} else {
  Say "Cloning character-skill-build fork -> $CharRoot"
  # Materialize only the pinned tree: checking out the default branch first can
  # convert unchanged vendor files under autocrlf before the pin adds -text.
  Invoke-Checked "git clone $($csb.origin)" { git clone --no-checkout $csb.origin $CharRoot }
  Invoke-Checked 'git remote add upstream' { git -C $CharRoot remote add upstream $csb.upstream }
  Invoke-Checked "git checkout $($csb.commit)" { git -C $CharRoot -c advice.detachedHead=false checkout $csb.commit }
}

$venvPy = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { Say 'Creating .venv'; Invoke-Checked 'python -m venv' { & $python[0] $python[1..9] -m venv (Join-Path $root '.venv') } }
Say 'Installing pinned Python requirements'
# A10 / SEC-2: no unpinned pip self-upgrade; the bundled pip of Python 3.11 installs the hash-pinned files.
Invoke-Checked 'pip install --require-hashes -r requirements.txt' { & $venvPy -m pip install -q --require-hashes -r (Join-Path $root 'requirements.txt') }
if ($Dev) { Invoke-Checked 'pip install --require-hashes -r requirements-dev.txt' { & $venvPy -m pip install -q --require-hashes -r (Join-Path $root 'requirements-dev.txt') } }
Invoke-Checked 'pip check' { & $venvPy -m pip check }

Say "FFmpeg $($lock.ffmpeg.version) (pinned, project-local toolsfmpeg; a system FFmpeg is left as it is)"
Invoke-Checked 'aether install-ffmpeg' { & $venvPy -m aethercartoon install-ffmpeg }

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

Say "HyperFrames $($lock.hyperframes_cli) runtime (locked npm ci + pinned chrome-headless-shell)"
$env:HYPERFRAMES_NO_TELEMETRY = '1'; $env:DO_NOT_TRACK = '1'
Invoke-Checked 'aether install-renderer' { & $venvPy -m aethercartoon install-renderer }

if ($WithHyperFramesSource) {
  $hf = $lock.dependencies.hyperframes
  if (-not (Test-Path (Join-Path $HfRoot 'package.json'))) {
    Say "Cloning HyperFrames fork -> $HfRoot"
    Invoke-Checked "git clone $($hf.origin)" { git clone --filter=blob:none $hf.origin $HfRoot }
    Invoke-Checked 'git remote add upstream' { git -C $HfRoot remote add upstream $hf.upstream }
  }
  if (-not (Get-Command bun -ErrorAction SilentlyContinue)) {
    Invoke-Checked 'winget install Oven-sh.Bun' { winget install --id Oven-sh.Bun -e --accept-source-agreements --accept-package-agreements --silent }
    Refresh-Path
  }
  Push-Location $HfRoot
  try {
    Invoke-Checked 'bun install --frozen-lockfile' { bun install --frozen-lockfile }
    Invoke-Checked 'bun run build' { bun run build }
  } finally { Pop-Location }
}

if ($Rhubarb) {
  Say "Rhubarb Lip Sync $($lock.rhubarb.version) (pinned, checksum-verified)"
  Invoke-Checked 'aether install-rhubarb' { & $venvPy -m aethercartoon install-rhubarb }
}

Say 'Doctor'
$env:AETHER_CHAR_ROOT = $CharRoot
Invoke-Checked 'aether doctor (see the FAIL rows above)' { & $venvPy -m aethercartoon doctor }
Say 'Installed. Make a film:  .\aether.ps1 produce examples\films\a-day-out.screenplay.json'
