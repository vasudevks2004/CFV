param([string]$DesktopPath = [Environment]::GetFolderPath('Desktop'))
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
$icon = Join-Path $root 'local_foundry\assets\brand\naadan.ico'
$legacyLauncher = Join-Path $root 'launch.bat'
$arguments = '-m local_foundry.desktop'
foreach ($required in @($python, $pythonw, $icon, (Join-Path $root 'local_foundry\desktop.py'))) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw "Missing app file: $required" }
}
if (-not (Test-Path -LiteralPath $DesktopPath -PathType Container)) {
    throw "Desktop directory does not exist: $DesktopPath"
}
$desktop = (Resolve-Path -LiteralPath $DesktopPath).Path
$shortcutPath = Join-Path $desktop 'naadan.ai.lnk'
$legacyPath = Join-Path $desktop 'Local Foundry.lnk'
$shell = New-Object -ComObject WScript.Shell

# Only migrate this checkout's old shortcut, and preserve unrelated desktop items.
$migrateLegacy = $false
if (Test-Path -LiteralPath $legacyPath) {
    $legacy = $shell.CreateShortcut($legacyPath)
    $migrateLegacy = $legacy.TargetPath -ieq $legacyLauncher
}
if (Test-Path -LiteralPath $shortcutPath) {
    $existing = $shell.CreateShortcut($shortcutPath)
    $projectOwned = ($existing.TargetPath -ieq $legacyLauncher) -or (
        ($existing.TargetPath -ieq $pythonw) -and ($existing.Arguments -eq $arguments)
    )
    if (-not $projectOwned) { throw "An unrelated shortcut already exists at $shortcutPath" }
} elseif ($migrateLegacy) {
    Move-Item -LiteralPath $legacyPath -Destination $shortcutPath
    $migrateLegacy = $false
}

$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$icon,0"
$shortcut.Description = 'naadan.ai - local AI workspace'
$shortcut.WindowStyle = 1
$shortcut.Save()

# Match the Qt window's identity so Windows groups and pins the branded app correctly.
@'
import sys
from win32com.propsys import propsys, pscon
from win32com.shell import shellcon
store = propsys.SHGetPropertyStoreFromParsingName(
    sys.argv[1], None, shellcon.GPS_READWRITE, propsys.IID_IPropertyStore
)
store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType('naadan.ai.Desktop'))
store.Commit()
'@ | & $python - $shortcutPath
if ($LASTEXITCODE -ne 0) { throw 'Could not set the naadan.ai Windows shortcut identity.' }

if ($migrateLegacy) {
    # Both paths are verified desktop shortcuts owned by this checkout.
    Remove-Item -LiteralPath $legacyPath
}
Write-Output "Created $shortcutPath"
