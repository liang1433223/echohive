$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  灵犀智唤 EchoHive - 启动桌面应用" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

$DesktopDir = Join-Path $Root "desktop"
Set-Location $DesktopDir

if (-not (Test-Path (Join-Path $DesktopDir "dist\index.html")) -or -not (Test-Path (Join-Path $DesktopDir "dist-electron\main.js"))) {
    Write-Host "[1/2] 首次构建 Electron 与 React 前端..." -ForegroundColor Yellow
    npm run build
}

Write-Host "[2/2] 启动灵犀智唤（将自动拉起本地 Python 语音与多智能体服务）..." -ForegroundColor Green
npx electron .
