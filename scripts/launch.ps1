param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Virtual environment missing. Run scripts/setup.ps1 first.' }
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_NO_CLOUD = '1'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$configuredUrl = & $python -m local_foundry.launch_config
if ($LASTEXITCODE -ne 0) { throw 'Invalid saved Ollama endpoint. Correct the local settings before launch.' }
$env:OLLAMA_HOST = $configuredUrl.Trim().Replace('http://', '')
if ($env:OLLAMA_HOST -notmatch '^(http://)?127\.0\.0\.1:\d+$') { throw 'OLLAMA_HOST must be a numeric loopback address.' }
$url = 'http://' + $env:OLLAMA_HOST.Replace('http://', '')
try { $version = Invoke-RestMethod "$url/api/version" -TimeoutSec 3 }
catch {
    $ollama = Get-Command ollama -ErrorAction Stop
    New-Item -ItemType Directory -Force (Join-Path $root 'data') | Out-Null
    Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root 'data\ollama-stdout.log') -RedirectStandardError (Join-Path $root 'data\ollama-stderr.log')
    $version = $null
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Milliseconds 500
        try { $version = Invoke-RestMethod "$url/api/version" -TimeoutSec 1; break } catch { }
    }
    if (-not $version) { throw 'Ollama did not start. Check data/ollama-stderr.log and OLLAMA_HOST. No model was downloaded.' }
}
$pin = Join-Path $root 'artifacts\benchmark\ollama-version.lock'
if (Test-Path -LiteralPath $pin) {
    $expected = (Get-Content -LiteralPath $pin -Raw).Trim()
    if ($version.version -ne $expected) { throw "Ollama $($version.version) differs from benchmark-pinned $expected. Rebenchmark before launch." }
} else { Write-Warning 'No offline benchmark has passed yet. This Ollama version is not certified or pinned.' }
Write-Output "Local Ollama $($version.version) at $url. The app serializes GPU access and unloads other models."
Write-Output 'For an existing Ollama server, set OLLAMA_MAX_LOADED_MODELS=1 in its environment and restart it to enforce the server limit too.'
if ($CheckOnly) { exit 0 }
& $python -m local_foundry.app
exit $LASTEXITCODE
