$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$backend = Join-Path $root 'backend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$envFile = Join-Path $backend '.env'

if (-not (Test-Path $python)) {
    throw 'Backend environment not found. Run .\scripts\windows\setup.ps1 first.'
}
if (-not (Test-Path $envFile)) {
    throw 'backend\.env not found. Run setup and configure the Gemini API key.'
}

Set-Location $backend
Write-Host 'Starting ProofPath API at http://127.0.0.1:8000' -ForegroundColor Cyan
& $python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
