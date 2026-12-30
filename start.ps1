# start.ps1 — Launch FastAPI Backend + Vue 3 Frontend locally on Windows
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$EnvFile = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"

# Ensure .env exists
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "[setup] Created .env from .env.example — add GEMINI_API_KEY to enable AI plans." -ForegroundColor Yellow
}

# Backend venv check
$VenvPython = Join-Path $Backend ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[backend] Creating Python virtual environment..." -ForegroundColor Cyan
    Push-Location $Backend
    python -m venv .venv
    & $VenvPython -m pip install -r requirements.txt
    Pop-Location
}

# Frontend node_modules check
$NodeModules = Join-Path $Frontend "node_modules"
if (-not (Test-Path $NodeModules)) {
    Write-Host "[frontend] Installing npm dependencies..." -ForegroundColor Cyan
    Push-Location $Frontend
    npm install
    Pop-Location
}

Write-Host "[launch] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Backend'; & '$VenvPython' -m uvicorn app.main:app --reload"

Write-Host "[launch] Starting Vue 3 dev server on http://localhost:5173 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Frontend'; npm run dev"

Write-Host ""
Write-Host "Ready!" -ForegroundColor Green
Write-Host "  App UI     : http://localhost:5173"
Write-Host "  API Docs   : http://127.0.0.1:8000/docs"
