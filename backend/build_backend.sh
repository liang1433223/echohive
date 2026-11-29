#!/usr/bin/env bash
set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BACKEND_DIR"

PY="$BACKEND_DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3 || command -v python)"
fi

echo "[Backend] Building standalone macOS echohive-backend via PyInstaller..."

"$PY" -m PyInstaller \
  --noconfirm \
  --clean \
  --onedir \
  --name echohive-backend \
  --collect-all sherpa_onnx \
  --collect-all sherpa_onnx_core \
  --collect-all sounddevice \
  --collect-all _sounddevice_data \
  --collect-all pypinyin \
  --hidden-import uvicorn.logging \
  --hidden-import uvicorn.loops \
  --hidden-import uvicorn.loops.auto \
  --hidden-import uvicorn.protocols \
  --hidden-import uvicorn.protocols.http \
  --hidden-import uvicorn.protocols.http.auto \
  --hidden-import uvicorn.protocols.websockets \
  --hidden-import uvicorn.protocols.websockets.auto \
  --hidden-import uvicorn.lifespan \
  --hidden-import uvicorn.lifespan.on \
  launcher.py

chmod +x "$BACKEND_DIR/dist/echohive-backend/echohive-backend"
echo "[Backend] Built successfully: backend/dist/echohive-backend/echohive-backend"
