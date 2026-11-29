#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
echo "=============================================="
echo "  灵犀智唤 EchoHive - 构建 macOS DMG/ZIP"
echo "=============================================="

bash "$ROOT/backend/build_backend.sh"

cd "$ROOT/desktop"
npm run dist:mac

echo "构建完成！成品位于 desktop/release/ 目录："
ls -lh "$ROOT/desktop/release/"*.{dmg,zip} 2>/dev/null || true
