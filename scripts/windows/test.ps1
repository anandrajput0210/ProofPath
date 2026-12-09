$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) { throw 'Backend virtual environment missing. Run .\scripts\windows\setup.ps1 first.' }

Write-Host '=== Backend regression tests ===' -ForegroundColor Cyan
Push-Location $backend
try {
    & $python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Backend tests failed.' }
}
finally { Pop-Location }

Write-Host '=== Source Coverage Map tests ===' -ForegroundColor Cyan
Push-Location $frontend
try {
    npm run test:source-coverage
    if ($LASTEXITCODE -ne 0) { throw 'Source Coverage Map tests failed.' }
    Write-Host '=== Grantly engine tests ===' -ForegroundColor Cyan
    npm run test:grantly-engine
    if ($LASTEXITCODE -ne 0) { throw 'Grantly engine tests failed.' }
    Write-Host '=== Frontend TypeScript check ===' -ForegroundColor Cyan
    npx tsc --noEmit
    if ($LASTEXITCODE -ne 0) { throw 'TypeScript check failed.' }
    Write-Host '=== Frontend production build ===' -ForegroundColor Cyan
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend production build failed.' }
}
finally { Pop-Location }

Write-Host 'All requested checks completed successfully.' -ForegroundColor Green
