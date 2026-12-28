$ErrorActionPreference = "Stop"

Write-Host "==> Syncing ReedEar environment & PyInstaller..." -ForegroundColor Cyan
uv sync --extra packaging

Write-Host "==> Building standalone Windows 11 Fluent bundle (dist/ReedEar)..." -ForegroundColor Cyan
uv run pyinstaller `
  --noconfirm `
  --clean `
  --windowed `
  --name "ReedEar" `
  --paths "src" `
  --add-data "src/reedear/i18n/locales;reedear/i18n/locales" `
  --exclude-module "pytest" `
  --exclude-module "ruff" `
  src/reedear/main.py

if (Test-Path "dist/ReedEar-Windows-x64.zip") {
    Remove-Item "dist/ReedEar-Windows-x64.zip" -Force
}
Compress-Archive -Path "dist/ReedEar/*" -DestinationPath "dist/ReedEar-Windows-x64.zip"
Write-Host "==> Done! Portable app created at dist/ReedEar/ReedEar.exe and dist/ReedEar-Windows-x64.zip" -ForegroundColor Green
