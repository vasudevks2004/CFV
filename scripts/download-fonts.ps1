$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$fontDir = Join-Path $root 'local_foundry\assets\vendor\fonts'
New-Item -ItemType Directory -Force $fontDir | Out-Null
Invoke-WebRequest 'https://raw.githubusercontent.com/rsms/inter/master/docs/font-files/InterVariable.ttf' -OutFile (Join-Path $fontDir 'InterVariable.ttf')
Invoke-WebRequest 'https://raw.githubusercontent.com/JetBrains/JetBrainsMono/master/fonts/ttf/JetBrainsMono-Regular.ttf' -OutFile (Join-Path $fontDir 'JetBrainsMono-Regular.ttf')
Write-Output 'Bundled Inter and JetBrains Mono TTF fonts. OFL license notices are in assets/vendor/licenses.'
