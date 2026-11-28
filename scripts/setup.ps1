param([switch]$DownloadAssets)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root
$localPython = Join-Path $root '.runtime\Python312\python.exe'
if (Test-Path -LiteralPath $localPython) { & $localPython -m venv .venv }
else { py -3.12 -m venv .venv }
if ($LASTEXITCODE -ne 0) { throw 'Install official Python 3.12 before setup.' }
& .\.venv\Scripts\python.exe -m pip install -r requirements.lock
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
if ($LASTEXITCODE -ne 0) { throw 'Application installation failed' }
if ($DownloadAssets) {
    npm.cmd ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Offline web tooling installation failed' }
    & .\.venv\Scripts\python.exe scripts/vendor_assets.py
    if ($LASTEXITCODE -ne 0) { throw 'Asset bundling failed' }
    & (Join-Path $PSScriptRoot 'download-fonts.ps1')
    & .\.venv\Scripts\python.exe -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed' }
}
Write-Output 'Core environment is ready. Run launch.bat. Models are downloaded separately and explicitly.'
