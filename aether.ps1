<#
.SYNOPSIS
  One-command interface to the AetherCartoon engine.
      .\aether.ps1 produce examples\films\a-day-out.screenplay.json
      .\aether.ps1 produce my.screenplay.json --width 1280 --height 720 --fps 24 --quality draft
      .\aether.ps1 produce my.screenplay.json --offline
      .\aether.ps1 batch examples\films
      .\aether.ps1 doctor | voices | cast | tts | verify
#>
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\env.ps1')
if (-not (Test-Path $py)) { throw "Not installed yet: run .\install.ps1" }
& $py -m aethercartoon @args
exit $LASTEXITCODE
