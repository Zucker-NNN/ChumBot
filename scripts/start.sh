#!/usr/bin/env bash
# Start AI Companion 1.1 Full. First run: automatically install dependencies.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -x ".venv/bin/python" ] || [ ! -f "web/dist/index.html" ]; then
  echo "[start] 首次运行，正在安装依赖并构建..."
  ./scripts/install.sh
fi

export COMPANION_CONFIG="${COMPANION_CONFIG:-config/config.yaml}"
HOST="$(.venv/bin/python -c "from app.config import load_settings; s=load_settings('$COMPANION_CONFIG'); print(s.app.host)")"
PORT="$(.venv/bin/python -c "from app.config import load_settings; s=load_settings('$COMPANION_CONFIG'); print(s.app.port)")"

echo "[start] http://${HOST}:${PORT}"
exec .venv/bin/python -m uvicorn app.main:app --host "$HOST" --port "$PORT" "$@"
