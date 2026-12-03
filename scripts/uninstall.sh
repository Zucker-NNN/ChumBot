#!/usr/bin/env bash
# Remove generated runtime files. User content (characters/lorebooks/voice packs)
# is preserved unless --purge is passed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PURGE=0
if [ "${1:-}" = "--purge" ]; then PURGE=1; fi

echo "将删除：.venv、web/node_modules、web/dist、.uv-cache、.pythons、.env、config/config.local.yaml、data/companion.db、data/audio_cache/*"
if [ "$PURGE" -eq 1 ]; then
  echo "并删除：config/characters、config/lorebooks、data/voice_packs、.tools"
fi
if [ "${UNINSTALL_YES:-0}" != "1" ]; then
  read -r -p "继续？[y/N] " answer
  case "$answer" in y|Y|yes|YES) ;; *) echo "已取消"; exit 0 ;; esac
fi

rm -rf .venv web/node_modules web/dist .uv-cache .pythons .tools
rm -f .env config/config.local.yaml data/companion.db data/companion.db-wal data/companion.db-shm
find data/audio_cache -type f ! -name '.gitkeep' -delete 2>/dev/null || true
find app -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true

if [ "$PURGE" -eq 1 ]; then
  rm -rf config/characters config/lorebooks data/voice_packs
  echo "运行时和用户数据已删除。你可以直接删除整个项目文件夹。"
else
  echo "运行时已删除；角色卡/世界书/语音包仍保留。"
  echo "要彻底删除项目：rm -rf \"$ROOT\""
fi
