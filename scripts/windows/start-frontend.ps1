$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$frontend = Join-Path $root 'frontend'

if (-not (Test-Path (Join-Path $frontend 'node_modules'))) {
    throw 'Frontend dependencies not found. Run .\scripts\windows\setup.ps1 first.'
}

Set-Location $frontend
Write-Host 'Starting ProofPath frontend. Open the Local URL printed by Vite.' -ForegroundColor Cyan
npm run dev
