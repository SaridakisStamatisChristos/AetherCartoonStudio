#!/usr/bin/env bash
# Reproducible Linux (Ubuntu 22.04/24.04) provisioning for AetherCartoon Studio. Run from the repo root:
#     bash scripts/provision-linux.sh            # needs: python3.11 (with lzma), node 22, git, curl
# Steps (each checked; fails on the first error): character-skill-build at the pinned commit, pinned project-local
# FFmpeg (aether install-ffmpeg: archive SHA-256 checked before extracting; a system FFmpeg is left as it is),
# .venv with pinned requirements, Kokoro model + voices verified by SHA-256, the locked HyperFrames runtime
# (aether install-renderer: npm ci from packaging/hyperframes/package-lock.json + pinned chrome-headless-shell).
# Works from a path with spaces or non-ASCII characters; stops at the first failing command (set -e).
# Optional: AETHER_RHUBARB=1 also provisions the pinned Rhubarb Lip Sync (aether install-rhubarb, checksum-verified).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CHAR_ROOT="${AETHER_CHAR_ROOT:-$HOME/character-skill-build}"
PY="${PYTHON:-python3.11}"
lock() { "$PY" -c "import json,sys; d=json.load(open(sys.argv[2], encoding='utf-8')); print(eval(sys.argv[1], {}, {'d': d}))" "$1" "$ROOT/aether.lock.json"; }

if [ -f "$CHAR_ROOT/tools/scene.py" ]; then
  echo "character-skill-build present at $CHAR_ROOT ($(git -C "$CHAR_ROOT" rev-parse --short HEAD)); left unchanged"
else
  git clone -q "$(lock "d['dependencies']['character-skill-build']['origin']")" "$CHAR_ROOT"
  git -C "$CHAR_ROOT" remote add upstream "$(lock "d['dependencies']['character-skill-build']['upstream']")"
  git -C "$CHAR_ROOT" -c advice.detachedHead=false checkout -q "$(lock "d['dependencies']['character-skill-build']['commit']")"
fi

[ -x "$ROOT/.venv/bin/python" ] || "$PY" -m venv "$ROOT/.venv"
# A10 / SEC-2: hash-pinned installs (no unpinned pip self-upgrade); separate calls, packaging is pinned in both files.
"$ROOT/.venv/bin/python" -m pip install -q --require-hashes -r "$ROOT/requirements.txt"
"$ROOT/.venv/bin/python" -m pip install -q --require-hashes -r "$ROOT/requirements-dev.txt"
"$ROOT/.venv/bin/python" -m pip check
"$ROOT/.venv/bin/python" -m aethercartoon install-ffmpeg

mkdir -p "$ROOT/models/kokoro"
for key in model voices; do
  file="$(lock "d['kokoro']['$key']['file']")"; url="$(lock "d['kokoro']['$key']['url']")"; sha="$(lock "d['kokoro']['$key']['sha256']")"
  dst="$ROOT/models/kokoro/$file"
  if [ ! -f "$dst" ] || [ "$(sha256sum "$dst" | cut -d' ' -f1)" != "$sha" ]; then
    curl --fail --location --silent --show-error --output "$dst.part" "$url"
    [ "$(sha256sum "$dst.part" | cut -d' ' -f1)" = "$sha" ] || { echo "SHA-256 mismatch: $file" >&2; rm -f "$dst.part"; exit 1; }
    mv "$dst.part" "$dst"
  fi
  echo "$file verified"
done

HYPERFRAMES_NO_TELEMETRY=1 "$ROOT/.venv/bin/python" -m aethercartoon install-renderer
if [ "${AETHER_RHUBARB:-0}" = "1" ]; then "$ROOT/.venv/bin/python" -m aethercartoon install-rhubarb; fi
AETHER_CHAR_ROOT="$CHAR_ROOT" "$ROOT/.venv/bin/python" -m aethercartoon doctor
