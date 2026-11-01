$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$venvPython = Join-Path $backend '.venv\Scripts\python.exe'

Write-Host '=== ProofPath setup ===' -ForegroundColor Cyan

if (-not (Get-Command py -ErrorAction SilentlyContinue) -and -not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw 'Python was not found. Install Python 3.11+ and reopen PowerShell.'
}
if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw 'Node.js and npm were not found. Install Node.js 22 LTS and reopen PowerShell.'
}

Write-Host 'Python:'; if (Get-Command py -ErrorAction SilentlyContinue) { py --version } else { python --version }
Write-Host 'Node:'; node --version
Write-Host 'npm:'; npm --version

if (-not (Test-Path $venvPython)) {
    Write-Host 'Creating backend virtual environment...'
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv (Join-Path $backend '.venv') }
    else { python -m venv (Join-Path $backend '.venv') }
}

Write-Host 'Installing backend dependencies...'
& $venvPython -m pip install -r (Join-Path $backend 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }

$envFile = Join-Path $backend '.env'
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $backend '.env.example') $envFile
    Write-Host 'Created backend\.env from .env.example.' -ForegroundColor Yellow
}

Write-Host 'Installing frontend dependencies...'
Push-Location $frontend
try {
    npm install
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
}
finally { Pop-Location }

Write-Host ''
Write-Host 'Setup finished.' -ForegroundColor Green
Write-Host 'Next: open backend\.env and set GEMINI_API_KEY.' -ForegroundColor Yellow
Write-Host 'Then run scripts\windows\start-backend.ps1 and scripts\windows\start-frontend.ps1 in two separate PowerShell windows.'
