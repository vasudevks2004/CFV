$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $desktop 'Local Foundry.lnk'))
$shortcut.TargetPath = Join-Path $root 'launch.bat'
$shortcut.WorkingDirectory = $root
$shortcut.Description = 'Local Foundry offline AI workspace'
$shortcut.WindowStyle = 7
$shortcut.Save()
Write-Output "Created $(Join-Path $desktop 'Local Foundry.lnk')"
