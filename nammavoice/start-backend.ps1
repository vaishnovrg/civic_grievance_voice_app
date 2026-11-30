$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw 'Python environment not found. See README.md for environment setup.'
}
Set-Location (Join-Path $PSScriptRoot 'backend')
& $python -m uvicorn app:app --host 127.0.0.1 --port 8000
exit $LASTEXITCODE
