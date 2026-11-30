# Windows compatibility shims

The character-skill-build tooling was written for macOS/Linux. These shims let the **unmodified**
fork run on Windows. The engine (`aethercartoon/config.py: Settings.env`) and `scripts/env.ps1` inject
them into child processes on Windows only.

| Upstream assumption | Symptom on Windows | Shim |
|---|---|---|
| `tools/chrome_run.py` calls `select.select()` on Chrome's stderr pipe | `OSError: [WinError 10038] … not a socket` | `sitecustomize.py` makes `select` poll pipes with `PeekNamedPipe` |
| `tools/film.py` runs `subprocess.run(['npx', …])` | `FileNotFoundError` (CreateProcess does not try `.cmd`) | `sitecustomize.py` resolves bare names via `shutil.which` (PATHEXT) |
| `tools/scenelib/timing.py` runs `sh tools/chrome.sh` | `FileNotFoundError: sh` | Git for Windows `bin` added to `PATH`; `CHROME` set to the discovered browser |
| `tools/peek.sh` and other `.sh` scripts call `python3` | `python3: command not found` | `bin/python3` → `exec python "$@"` |
| `tools/cues.py` runs Rhubarb on the WAV inside the compile output folder | Rhubarb 1.14.0 is not long-path aware: `Could not open sound file` once the path reaches 260 characters (NEW-A5-01) | `sitecustomize.py` passes a short temporary copy of such a file argument to `rhubarb.exe` |
| Help text and output contain `→` and Vietnamese | `UnicodeEncodeError: 'charmap'` | `PYTHONUTF8=1`, `PYTHONIOENCODING=utf-8` |

`sitecustomize.py` loads only when `compat/win` is on `PYTHONPATH` and is a no-op on other platforms.
`tests/test_windows_shim.py` covers it.
