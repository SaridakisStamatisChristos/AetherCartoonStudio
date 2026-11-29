# Dot-source:  . .\scripts\env.ps1   Refreshes PATH for this session only (never persisted) and sets the
# variables + Windows shims used by the upstream tools. aether.ps1 loads it automatically.
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
$env:HYPERFRAMES_NO_TELEMETRY = '1'
$env:DO_NOT_TRACK = '1'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:ONNX_PROVIDER = 'CPUExecutionProvider'
$global:workspace = Split-Path -Parent $PSScriptRoot
$global:charRoot  = if ($env:CHAR_ROOT) { $env:CHAR_ROOT } else { Join-Path $HOME 'character-skill-build' }
$global:hfRoot    = if ($env:HF_ROOT)   { $env:HF_ROOT }   else { Join-Path $HOME 'hyperframes' }
$global:out       = Join-Path $workspace 'outputs'
$global:py        = Join-Path $workspace '.venv\Scripts\python.exe'
if (-not $env:HYPERFRAMES_VERSION) { $env:HYPERFRAMES_VERSION = '0.9.52' }
# character-skill-build shells out to `sh tools/chrome.sh`; Git for Windows provides sh.exe.
$gitBin = Join-Path $env:ProgramFiles 'Git\bin'
if ((Test-Path $gitBin) -and ($env:Path -notlike "*$gitBin*")) { $env:Path = "$env:Path;$gitBin" }
if (-not $env:CHROME) {
  foreach ($c in @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")) {
    if (Test-Path $c) { $env:CHROME = $c.Replace('\','/'); break }
  }
}
# Windows select() shim for tools/chrome_run.py (see compat/win/sitecustomize.py); inherited by child Python processes.
$shim = Join-Path $workspace 'compat\win'
if ($env:PYTHONPATH -notlike "*$shim*") { $env:PYTHONPATH = if ($env:PYTHONPATH) { "$shim;$env:PYTHONPATH" } else { $shim } }
# `python3` for upstream sh scripts (tools/peek.sh etc.), visible to Git sh only.
$shimBin = Join-Path $workspace 'compat\win\bin'
if ($env:Path -notlike "*$shimBin*") { $env:Path = "$env:Path;$shimBin" }
