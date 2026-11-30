param([string]$Serial = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$apk = Join-Path $projectRoot 'dist\naadan-ai-android.apk'
if (-not (Test-Path -LiteralPath $apk)) { throw 'Build the installer with scripts/build-mobile.ps1 first.' }
$adbCommand = Get-Command adb.exe -ErrorAction SilentlyContinue
$adb = if ($adbCommand) { $adbCommand.Source } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe' }
if (-not (Test-Path -LiteralPath $adb)) { throw 'Android platform-tools (adb) are required for USB installation. You can also transfer and open the APK on your phone.' }
if (-not $Serial) {
    $phones = @(& $adb devices | Select-Object -Skip 1 | Where-Object { $_ -match '^([^\s]+)\s+device$' -and $_ -notmatch '^emulator-' } | ForEach-Object { ($_ -split '\s+')[0] })
    if ($phones.Count -ne 1) { throw 'Connect one Android phone, enable USB debugging and accept its authorization prompt; or specify -Serial for the intended device.' }
    $Serial = $phones[0]
}
& $adb -s $Serial install -r $apk
if ($LASTEXITCODE -ne 0) { throw 'Installation failed. No existing app or phone data was removed.' }
& $adb -s $Serial shell am start -n ai.naadan.mobile/.MainActivity
if ($LASTEXITCODE -ne 0) { throw 'Installed, but Android could not open the app automatically.' }
Write-Output 'naadan.ai is installed. Choose Connect phone at the top of the laptop app to pair it.'
