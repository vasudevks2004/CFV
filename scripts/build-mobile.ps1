param([string]$JavaHome = 'C:\Program Files\Java\jdk-24', [string]$AndroidSdk = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$androidRoot = Join-Path $projectRoot 'mobile\android'
if (-not $AndroidSdk) { $AndroidSdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
if (-not (Test-Path -LiteralPath (Join-Path $JavaHome 'bin\keytool.exe'))) { throw 'Set -JavaHome to a working JDK 17 or newer.' }
if (-not (Test-Path -LiteralPath (Join-Path $AndroidSdk 'platforms\android-37.0\android.jar') -PathType Leaf)) {
    throw 'Install Android SDK platform 37.0 first (platforms;android-37.0).'
}
$sdkProperty = 'sdk.dir=' + $AndroidSdk.Replace('\', '/').Replace(':', '\:')
[IO.File]::WriteAllText((Join-Path $androidRoot 'local.properties'), $sdkProperty + "`n", [Text.UTF8Encoding]::new($false))
$signingRoot = Join-Path $projectRoot 'data\android-signing'
New-Item -ItemType Directory -Path $signingRoot -Force | Out-Null
$keyStore = Join-Path $signingRoot 'naadan-ai.p12'
$protectedPassword = Join-Path $signingRoot 'password.dpapi'
$oldJavaHome = $env:JAVA_HOME
try {
    Add-Type -AssemblyName System.Security
    if (Test-Path -LiteralPath $keyStore) {
        if (-not (Test-Path -LiteralPath $protectedPassword)) { throw 'The signing password is missing. Restore it rather than replacing the signing identity.' }
        $secretBytes = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($protectedPassword), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
        $env:NAADAN_KEYSTORE_PASSWORD = [Text.Encoding]::UTF8.GetString($secretBytes)
    } else {
        $secretBytes = New-Object byte[] 32
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($secretBytes)
        $env:NAADAN_KEYSTORE_PASSWORD = [Convert]::ToBase64String($secretBytes)
        $encrypted = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($env:NAADAN_KEYSTORE_PASSWORD), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
        [IO.File]::WriteAllBytes($protectedPassword, $encrypted)
        & (Join-Path $JavaHome 'bin\keytool.exe') -genkeypair -noprompt -storetype PKCS12 -keystore $keyStore -alias naadan-ai -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=naadan.ai local Android app' -storepass:env NAADAN_KEYSTORE_PASSWORD -keypass:env NAADAN_KEYSTORE_PASSWORD
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the local signing identity.' }
    }
    $env:JAVA_HOME = $JavaHome
    Push-Location -LiteralPath $androidRoot
    try {
        & .\gradlew.bat --no-daemon assembleRelease assembleReleaseAndroidTest lintRelease
        if ($LASTEXITCODE -ne 0) { throw 'Android build or lint failed.' }
    } finally { Pop-Location }
    $outputRoot = Join-Path $projectRoot 'dist'
    New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
    $apk = Join-Path $outputRoot 'naadan-ai-android.apk'
    Copy-Item -LiteralPath (Join-Path $androidRoot 'app\build\outputs\apk\release\app-release.apk') -Destination $apk -Force
    & (Join-Path $AndroidSdk 'build-tools\36.0.0\apksigner.bat') verify --print-certs $apk
    if ($LASTEXITCODE -ne 0) { throw 'APK signature verification failed.' }
    Get-FileHash -LiteralPath $apk -Algorithm SHA256 | Format-List Algorithm,Hash,Path
    Write-Output "Android installer: $apk"
} finally {
    $env:NAADAN_KEYSTORE_PASSWORD = $null
    $env:JAVA_HOME = $oldJavaHome
}
