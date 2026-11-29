#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
echo "========================================"
echo "  灵犀智唤 EchoHive - macOS 启动"
echo "========================================"

cd "$ROOT/desktop"
if [ ! -f "dist/index.html" ] || [ ! -f "dist-electron/main.js" ]; then
  echo "[1/2] 首次构建 Electron 与 React 前端..."
  npm run build
fi

echo "[2/2] 启动灵犀智唤（自动拉起本地 Python 语音与多智能体服务）..."
npx electron .
