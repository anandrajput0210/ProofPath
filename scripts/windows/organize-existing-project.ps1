$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

$required = @(
    'README.md',
    'docs\architecture.md',
    'docs\development.md',
    'docs\security-and-evidence.md',
    'docs\validation-scenarios.md',
    'scripts\windows\setup.ps1',
    'scripts\windows\start-backend.ps1',
    'scripts\windows\start-frontend.ps1',
    'scripts\windows\test.ps1',
    'frontend\src\components\SourceCoverageMap.tsx',
    'frontend\src\features\reporting\coverageMapModel.ts',
    'backend\migrations\001_initial_schema.sql'
)

foreach ($relativePath in $required) {
    if (-not (Test-Path (Join-Path $root $relativePath))) {
        throw "The organized project file is missing: $relativePath. Extract the organization patch into the project root first."
    }
}

# Remove superseded root-level notes and launch scripts after their replacements exist.
$obsoleteRootFiles = @(
    'FINAL-BUNDLE-STATUS.md',
    'FINAL-REVIEW-AND-HARDENING.md',
    'HACKATHON-FEATURE-UPGRADE.md',
    'PHASE4-TEST-RESULTS.txt',
    'PHASE5-TEST-RESULTS.txt',
    'PHASE4-VALIDATION-GUIDE.md',
    'REPORT-UI-REFINEMENT.md',
    'TYPESCRIPT-WINDOWS-FIX.md',
    'ProofPath-Final-Review-Notes.md',
    'SETUP-WINDOWS.ps1',
    'RUN-BACKEND-WINDOWS.ps1',
    'RUN-FRONTEND-WINDOWS.ps1',
    'TEST-WINDOWS.ps1',
    'REMOVE-OLD-WINDOWS-COLLISIONS.ps1'
)
foreach ($name in $obsoleteRootFiles) {
    $path = Join-Path $root $name
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        Remove-Item -LiteralPath $path -Force
    }
}

# Remove old flat frontend filenames after confirming the replacements exist.
$obsoleteFrontendFiles = @(
    'frontend\src\SourceCoverageMapView.tsx',
    'frontend\src\sourceCoverageModel.ts',
    'frontend\tests\sourceCoverageMap.test.ts'
)
foreach ($relativePath in $obsoleteFrontendFiles) {
    $path = Join-Path $root $relativePath
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        Remove-Item -LiteralPath $path -Force
    }
}

# Remove phase-numbered test filenames after behavior-based replacements are present.
$obsoleteBackendTests = @(
    'test_api_claims.py',
    'test_claim_extraction.py',
    'test_gemini_schema_config.py',
    'test_phase3_multi_source.py',
    'test_phase4_intelligence.py',
    'test_phase4_validation_fixtures.py',
    'test_phase5_persistence.py'
)
foreach ($name in $obsoleteBackendTests) {
    $path = Join-Path (Join-Path $root 'backend\tests') $name
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        Remove-Item -LiteralPath $path -Force
    }
}

$oldMigration = Join-Path $root 'backend\migrations\001_phase5_postgresql.sql'
if (Test-Path -LiteralPath $oldMigration -PathType Leaf) {
    Remove-Item -LiteralPath $oldMigration -Force
}

# Remove generated Python caches only. Keep .env, databases, database backups,
# virtual environments, node_modules, and all user data intact.
foreach ($relativePath in @('backend\app\__pycache__', 'backend\tests\__pycache__', 'backend\.pytest_cache')) {
    $path = Join-Path $root $relativePath
    if (Test-Path -LiteralPath $path -PathType Container) {
        Remove-Item -LiteralPath $path -Recurse -Force
    }
}

Write-Host 'Project files are organized.' -ForegroundColor Green
Write-Host 'Preserved: backend\.env, backend\proofpath.db, database backups, backend\.venv, and frontend\node_modules.' -ForegroundColor Cyan
Write-Host 'Next: run scripts\windows\test.ps1 to verify the project.' -ForegroundColor Yellow
