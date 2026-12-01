param(
    [string]$Package = '',
    [string]$InstallRoot = '',
    [string]$ResultPath = '',
    [switch]$Quiet
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
if (-not $Package) {
    $candidates = @(Get-ChildItem -LiteralPath (Join-Path $projectRoot 'dist') -Filter 'naadan-ai-desktop-*.zip' -File)
    if ($candidates.Count -ne 1) { throw 'Pass -Package with the signed desktop ZIP to install.' }
    $Package = $candidates[0].FullName
}
$Package = (Resolve-Path -LiteralPath $Package).Path
$setup = Join-Path $projectRoot 'dist\naadan.ai Setup.exe'
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$arguments = @('--package', $Package, '--legacy-root', $projectRoot)
if ($InstallRoot) { $arguments += @('--install-root', [IO.Path]::GetFullPath($InstallRoot)) }
if ($ResultPath) { $arguments += @('--result', [IO.Path]::GetFullPath($ResultPath)) }
if ($Quiet) { $arguments += '--quiet' }
if (Test-Path -LiteralPath $setup -PathType Leaf) {
    # Source-controlled verifier/anchor were built before the payload. The ZIP
    # cannot supply or replace this installer's trust key.
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $setup
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    foreach ($argument in $arguments) { $start.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::Start($start)
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) { throw 'Desktop verification or installation failed. Existing versions and app data were retained.' }
} elseif (Test-Path -LiteralPath $python -PathType Leaf) {
    Push-Location -LiteralPath $projectRoot
    try {
        & $python -m local_foundry.release_update @arguments
        if ($LASTEXITCODE -ne 0) { throw 'Desktop verification or installation failed.' }
    } finally { Pop-Location }
} else { throw 'The trusted setup verifier is missing. Build the desktop installer first.' }
Write-Output 'Installed verified naadan.ai for this Windows account. Previous releases and app data were retained.'
