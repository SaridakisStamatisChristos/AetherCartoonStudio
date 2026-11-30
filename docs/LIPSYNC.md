# Lip sync

The mouth cues come from the pinned character compiler (character-skill-build `tools/scene.py --cues`, which runs
`tools/cues.py`). AetherCartoon Studio picks the backend, passes it explicitly and records it. The forks are not
modified (`aethercartoon/lipsync.py`).

| Backend | Needs | Mouth shapes |
|---|---|---|
| `rhubarb` | Rhubarb Lip Sync 1.14.0 (pinned, optional) | Phoneme recognition (PocketSphinx, US-English acoustic model), all nine Rhubarb shapes A–H, X |
| `spectral` | nothing | Estimated from where the voice's energy sits in each 20 ms frame. Not speech recognition |
| `amplitude` | nothing | Opens with loudness only (X, A–D) |
| `auto` (default) | — | `rhubarb` if the **pinned** Rhubarb build is installed, otherwise `spectral` |

Choose the backend with `output.lipsync` in the screenplay or `--lipsync` on `produce` / `batch` (the flag wins and is
recorded as an override).

- **`rhubarb` is strict.** If Rhubarb is missing, does not run, or is not the pinned build, production stops before
  any work with exit 1 and tells you how to install it. With `--dev` an unpinned build may be used; the film is then
  marked not release-qualified.
- **`auto` never hides a fallback.** The manifest records why Rhubarb was not used, and `phoneme_based` is false.
- The compiler always gets the resolved backend, never upstream's own `auto` (that one switches silently when any
  `rhubarb` appears on `PATH`). `RHUBARB` is set to the verified executable only when Rhubarb was selected.

## What is recorded

`manifest.json` (schema 4) contains:

```json
"lipsync": {"requested": "auto", "selected": "rhubarb", "phoneme_based": true, "fallback": null,
            "rhubarb": {"origin": "installed", "exe_name": "rhubarb.exe", "version": "1.14.0",
                        "runtime_sha256": "eb1c2571…", "platform": "windows-x64", "pinned": true, "problem": null},
            "dev_problem": null}
```

- The compile-stage cache key includes the selected backend. It includes the Rhubarb runtime digest only when Rhubarb
  was used, so installing or updating Rhubarb never invalidates spectral or amplitude builds.
- After compiling, every cue file must carry the selected backend's label, or nothing is cached.
- `verify` re-derives the requested backend from the screenplay and its recorded overrides. It fails the `cues` check
  if any of these disagree with the record: the request, the selected backend, the `phoneme_based` flag, the fallback
  reason, the Rhubarb identity, or a cue file's label.
- Generations made before A5 (schema 3) still verify; their cue labels are reported as not checked.

## Installing Rhubarb (optional)

Rhubarb is never downloaded during production. To provision it, run this once while online:

```powershell
.\aether.ps1 install-rhubarb                 # or: install.ps1 -Rhubarb ;  Linux: AETHER_RHUBARB=1 bash scripts/provision-linux.sh
```

The command downloads the pinned release archive and checks its SHA-256 and size **before** extracting. It keeps
only the executable, `res/` and the license, and checks the runtime digest after extraction. The result goes into
`tools/rhubarb/1.14.0-<platform>/` (git-ignored; `AETHER_RHUBARB_DIR` moves it) in one atomic step. Any mismatch
installs nothing.

To install by hand, download the archive yourself, check it, then pass it to the command. This needs no network:

| Platform | Archive | SHA-256 | Bytes |
|---|---|---|---|
| windows-x64 | [Rhubarb-Lip-Sync-1.14.0-Windows.zip](https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/Rhubarb-Lip-Sync-1.14.0-Windows.zip) | `62fa416a8d5e382a3828ee4bef358ce520d0b4cabdeaea75a7ac266d098d1fe3` | 87374842 |
| linux-x64 | [Rhubarb-Lip-Sync-1.14.0-Linux.zip](https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/Rhubarb-Lip-Sync-1.14.0-Linux.zip) | `a9a9074862cff47b2d59b8bf399a678a3b0b74f9452ad6ad94cb292913dd8667` | 87225003 |

```powershell
certutil -hashfile Rhubarb-Lip-Sync-1.14.0-Windows.zip SHA256      # Linux: sha256sum Rhubarb-Lip-Sync-1.14.0-Linux.zip
.\aether.ps1 install-rhubarb --from-zip Rhubarb-Lip-Sync-1.14.0-Windows.zip
.\aether.ps1 doctor                                                 # "rhubarb (optional) 1.14.0 via installed, pinned build verified"
```

A Rhubarb found through `RHUBARB` or `PATH` is used only if it matches the pin: version 1.14.0 and the SHA-256 over
the executable plus every file under `res/`.

**Where the pins come from.** Upstream publishes no checksums; GitHub shows no digest for these assets. The values
above are trust-on-first-use: they were recorded on 2026-11-30 from the official v1.14.0 release assets, and the byte
sizes match the release API. CI downloads the archives again on fresh runners and checks them against the pins.

**Supported platforms:** Windows x64 and Linux x64, both exercised in CI. macOS and ARM have no pin; there,
`rhubarb` fails clearly and `auto` falls back to `spectral`.

**License.** Rhubarb is MIT-licensed. Its bundled components are permissive (see `THIRD_PARTY_NOTICES.md` and
`LICENSE.md` next to the installed executable). AetherCartoon Studio does not redistribute it.

## Known limits

- **Windows long paths (NEW-A5-01).** Rhubarb 1.14.0 cannot open input paths of 260 characters or more, and it
  rejects a `\\?\` prefix too. The Windows shim (`compat/win/sitecustomize.py`) hands it a short temporary copy of
  such a file.
- **No transcript.** The pinned `scene.py` does not forward the line text to Rhubarb's `--dialog` option, though
  `cues.py` supports it. Productions therefore use Rhubarb without the transcript. The A5 measurement compares both
  modes on the same clips. Using the transcript in production would need a change at the integration boundary; it
  is deferred with that evidence.
- **US English only.** The PocketSphinx recognizer is US-English. The library voices are en-us and en-gb, and
  non-English words are recognized as English sounds.
- **Not measured as perceptual quality.** The verifier checks structure, the label against the record, agreement of
  open shapes with voiced audio, and the rendered mouth following the rig. It does not score phoneme accuracy and
  makes no claim that Rhubarb looks better than spectral. Measured comparisons:
  [campaign-a/evidence/A5-lipsync-20261130.md](campaign-a/evidence/A5-lipsync-20261130.md).
