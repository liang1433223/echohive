$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  灵犀智唤 EchoHive - 构建 Windows EXE 安装包" -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan

& (Join-Path $Root "backend\build_backend.ps1")

Set-Location (Join-Path $Root "desktop")
$env:ELECTRON_MIRROR = "https://npmmirror.com/mirrors/electron/"
$env:ELECTRON_BUILDER_BINARIES_MIRROR = "https://npmmirror.com/mirrors/electron-builder-binaries/"

npm run dist:win

Write-Host "构建完成！成品位于 desktop\release\ 目录：" -ForegroundColor Green
Get-ChildItem (Join-Path $Root "desktop\release\*.exe") | Select-Object Name, @{Name="SizeMB";Expression={[math]::Round($_.Length/1MB, 1)}}
