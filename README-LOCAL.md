# Local operations cheat sheet (Windows PowerShell)

Run all commands from the repository folder. `scripts\env.ps1` refreshes PATH for the session and sets
`$workspace`, `$charRoot`, `$hfRoot`, `$out` and `$py`, plus the Windows shims for the upstream tools.

## Setup (once)

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1            # tools check, FFmpeg, fork clone, venv, models, npm cache, doctor
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Dev        # + pytest
powershell -ExecutionPolicy Bypass -File .\install.ps1 -WithHyperFramesSource   # + HyperFrames fork: bun install + build
.\aether.ps1 doctor
```

## Make films

```powershell
.\aether.ps1 produce examples\films\a-day-out.screenplay.json                    # 1080p, verified
.\aether.ps1 produce examples\films\a-day-out.screenplay.json --quality draft --width 1280 --height 720
.\aether.ps1 produce examples\films\hello.screenplay.json --offline              # after one online install
.\aether.ps1 batch examples\films
.\aether.ps1 verify outputs\a-day-out
```

Outputs: `outputs\<film-id>\film.mp4 · film.srt · film.jpg · manifest.json · verify.json · continuity.png`.

## Speech only

```powershell
.\aether.ps1 voices
.\aether.ps1 tts --text "Hello from Kokoro." --voice af_heart --out outputs\hello.wav
```

## Studios

```powershell
# character-skill-build studio (rig editor; Vietnamese UI) -> http://127.0.0.1:8300/studio/
. .\scripts\env.ps1; Set-Location $charRoot; python tools\serve.py

# HyperFrames source studio (needs install.ps1 -WithHyperFramesSource) -> http://127.0.0.1:5190/
. .\scripts\env.ps1; Set-Location $hfRoot; bun run dev
```

## Upstream tools directly (same shims)

```powershell
. .\scripts\env.ps1; Set-Location $charRoot
python tools\scene.py "$workspace\build\hello\hello\src\scene.json" -o "$out\manual-hello"   # compile one scene
sh tools/peek.sh "$out\manual-hello\index.html" "" "" --mouth=1          # lip-sync strip -> $out\manual-hello\peek-mouth1.png
# (peek.sh only understands /c/... style output paths, so let it write next to the composition)
npx.cmd --yes hyperframes@0.9.52 render --fps 30 -o "$out\manual.mp4" "$out\manual-hello"    # render
node "$hfRoot\packages\cli\bin\hyperframes.mjs" render -o "$out\fork-cli.mp4" "$out\manual-hello"  # locally built fork CLI
```

## Tests and verification tools

```powershell
.\.venv\Scripts\python.exe -m pytest -q
$env:AETHER_INTEGRATION = '1'; .\.venv\Scripts\python.exe -m pytest tests\test_integration.py -q
.\scripts\offline_probe.ps1          # offline production + TCP connection audit of every child process
```

## Housekeeping

`cache\` (speech, renders, parts) and `build\` can be deleted at any time; deleting them only costs
re-rendering. `models\` holds the 354 MB of Kokoro files that `install.ps1` re-downloads if missing.
