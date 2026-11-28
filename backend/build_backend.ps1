$ErrorActionPreference = "Stop"
$BackendDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $BackendDir

$Py = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    $Py = "python"
}

Write-Host "[Backend] Building standalone echohive-backend.exe via PyInstaller..." -ForegroundColor Cyan

& $Py -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --name echohive-backend `
    --collect-all sherpa_onnx `
    --collect-all sherpa_onnx_core `
    --collect-all sounddevice `
    --collect-all _sounddevice_data `
    --collect-all pypinyin `
    --collect-all pyttsx3 `
    --hidden-import pyttsx3.drivers `
    --hidden-import pyttsx3.drivers.sapi5 `
    --hidden-import uvicorn.logging `
    --hidden-import uvicorn.loops `
    --hidden-import uvicorn.loops.auto `
    --hidden-import uvicorn.protocols `
    --hidden-import uvicorn.protocols.http `
    --hidden-import uvicorn.protocols.http.auto `
    --hidden-import uvicorn.protocols.websockets `
    --hidden-import uvicorn.protocols.websockets.auto `
    --hidden-import uvicorn.lifespan `
    --hidden-import uvicorn.lifespan.on `
    launcher.py

Write-Host "[Backend] Built successfully: backend\dist\echohive-backend\echohive-backend.exe" -ForegroundColor Green
