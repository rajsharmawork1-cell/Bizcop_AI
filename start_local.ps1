# BizScope AI — One-Command Local Disk Launcher (Windows PowerShell)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"

Write-Host "=== BizScope AI Local Disk Startup ===" -ForegroundColor Cyan

# Ensure backend database migrations & optional demo seed are ready
Push-Location $BackendDir
if (-not (Test-Path ".env")) {
    Copy-Item "..\.env.example" ".env"
}
& ".\.venv\Scripts\alembic.exe" upgrade head
& ".\.venv\Scripts\python.exe" -m app.db.seed
Pop-Location

Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
$BackendProc = Start-Process -FilePath (Join-Path $BackendDir ".venv\Scripts\uvicorn.exe") `
    -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -PassThru

Write-Host "Starting Vite React frontend on http://localhost:5173 ..." -ForegroundColor Green
Write-Host "Demo Account: demo@bizscope.example.com / DemoPass123!" -ForegroundColor Yellow
Write-Host "Press Ctrl+C to stop." -ForegroundColor DarkGray

try {
    Push-Location $FrontendDir
    npm run dev
}
finally {
    Pop-Location
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force
    }
}
