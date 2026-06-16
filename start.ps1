# start.ps1 — Launch QA Workflow Dashboard (FastAPI backend + Streamlit frontend)
param(
    [switch]$InstallDeps,
    [switch]$InstallPlaywright
)

$root = $PSScriptRoot

if ($InstallDeps) {
    Write-Host "Installing Python dependencies..." -ForegroundColor Cyan
    pip install -r "$root\requirements.txt"
}

if ($InstallPlaywright) {
    Write-Host "Installing Playwright Chromium browser..." -ForegroundColor Cyan
    playwright install chromium
}

# Verify .env exists
if (-not (Test-Path "$root\.env")) {
    Write-Host "WARNING: .env not found. Copy .env.example → .env and fill in your credentials." -ForegroundColor Yellow
    Write-Host "  Copy-Item '$root\.env.example' '$root\.env'" -ForegroundColor Yellow
    Write-Host ""
}

Write-Host "Starting QA Workflow Dashboard..." -ForegroundColor Cyan
Write-Host ""

# Start FastAPI backend in a new terminal window
$apiCmd = "Set-Location '$root'; python api.py; Read-Host 'Press Enter to close'"
Start-Process pwsh -ArgumentList "-NoExit", "-Command", $apiCmd

# Brief pause so the backend initialises before the frontend connects
Start-Sleep -Seconds 2

# Start Streamlit frontend in a new terminal window
$uiCmd = "Set-Location '$root'; streamlit run app.py; Read-Host 'Press Enter to close'"
Start-Process pwsh -ArgumentList "-NoExit", "-Command", $uiCmd

Write-Host "  Backend  → http://localhost:8000      (FastAPI)" -ForegroundColor Green
Write-Host "  Frontend → http://localhost:8501      (Streamlit)" -ForegroundColor Green
Write-Host "  API Docs → http://localhost:8000/docs (Swagger UI)" -ForegroundColor Green
Write-Host ""
Write-Host "Both services are running in separate windows." -ForegroundColor Yellow
Write-Host "Close those windows (or Ctrl+C inside them) to stop the services." -ForegroundColor Yellow
