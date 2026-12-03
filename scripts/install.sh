#!/usr/bin/env bash
# AI Companion 1.1 Full — first-time installer (Ubuntu / Debian / macOS).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
info() { echo -e "${GREEN}[install]${NC} $*"; }
warn() { echo -e "${YELLOW}[warn]${NC} $*"; }
die()  { echo -e "${RED}[error]${NC} $*" >&2; exit 1; }

# Keep downloads inside the project; no global uv/npm state required.
export UV_CACHE_DIR="${UV_CACHE_DIR:-$ROOT/.uv-cache}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$ROOT/.pythons}"
export npm_config_cache="${npm_config_cache:-$ROOT/web/.npm-cache}"
export npm_config_logs_dir="${npm_config_logs_dir:-$ROOT/web/.npm-logs}"

command -v node >/dev/null 2>&1 || die "需要 Node.js 20+：https://nodejs.org/"
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -ge 20 ] || die "Node.js 需要 >= 20（当前 $(node -v)）"
info "Node.js $(node -v)"

if ! command -v uv >/dev/null 2>&1; then
  info "安装 uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
info "uv $(uv --version)"

info "安装 Python 3.11（项目内）..."
uv python install 3.11

if [ ! -x ".venv/bin/python" ]; then
  info "创建 Python 虚拟环境..."
  uv venv --python 3.11 .venv
fi

info "安装后端依赖（首次会下载 Piper/onnxruntime，约 1–2 分钟）..."
uv pip install --python .venv/bin/python -r requirements.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
  warn "已创建 .env；DeepSeek Key 也可在页面控制面板里填写。"
fi

# Optional offline Chinese fallback. Full_version ships a local copy in .tools/,
# so this usually only runs if that directory was removed.
if ! command -v espeak-ng >/dev/null 2>&1 && [ ! -x ".tools/espeak-ng/usr/bin/espeak-ng" ]; then
  info "安装离线中文兜底 eSpeak-ng..."
  ./scripts/install-espeak.sh || warn "eSpeak 未安装；Piper/Edge/OpenAI TTS 仍可用。"
fi

info "安装前端依赖..."
(cd web && npm install --no-audit --no-fund)

info "构建复古前端..."
(cd web && npm run build)

info "安装完成。"
cat <<EOF

启动：
  ./scripts/start.sh

打开：
  http://127.0.0.1:8001

卸载：
  ./scripts/uninstall.sh

EOF
