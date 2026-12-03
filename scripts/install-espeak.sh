#!/usr/bin/env bash
# Optional offline Chinese TTS fallback.  Uses espeak-ng (robotic but reliable).
# Prefers a normal apt install; falls back to extracting the .deb into .tools/
# without sudo (the system libespeak-ng/data packages must already exist).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if command -v espeak-ng >/dev/null 2>&1; then
  echo "espeak-ng already installed: $(command -v espeak-ng)"
  exit 0
fi

if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  echo "Installing espeak-ng via apt (sudo)..."
  sudo apt-get update -qq && sudo apt-get install -y espeak-ng
  exit 0
fi

echo "sudo is not available non-interactively; extracting a local espeak-ng binary..."
mkdir -p .tools
cd .tools
rm -f espeak-ng_*.deb
apt-get download espeak-ng
deb="$(ls -1 espeak-ng_*.deb | head -1)"
rm -rf espeak-ng
mkdir -p espeak-ng
dpkg-deb -x "$deb" espeak-ng
cd "$ROOT"
if [ -x ".tools/espeak-ng/usr/bin/espeak-ng" ]; then
  echo "Local eSpeak installed: .tools/espeak-ng/usr/bin/espeak-ng"
  echo "If synthesis fails, install the data package: sudo apt install espeak-ng-data libespeak-ng1"
else
  echo "Could not install espeak-ng; install manually: sudo apt install espeak-ng" >&2
  exit 1
fi
