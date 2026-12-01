param(
    [ValidateSet('Inspect','Repair')][string]$Action = 'Inspect',
    [Parameter(Mandatory=$true)][string]$Program,
    [Parameter(Mandatory=$true)][string]$Address,
    [ValidateRange(1024,65535)][int]$Port = 8765,
    [string]$OutputPath = ''
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$programPath = [IO.Path]::GetFullPath($Program)
$ip = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $Address -ErrorAction Stop | Select-Object -First 1
if (-not $ip) { throw 'Choose the Wi-Fi address of this laptop.' }
$connectionProfile = Get-NetConnectionProfile -InterfaceIndex $ip.InterfaceIndex -ErrorAction SilentlyContinue | Select-Object -First 1
$category = if ($connectionProfile) { [string]$connectionProfile.NetworkCategory } else { 'Unknown' }
$interfaceAlias = [string]$ip.InterfaceAlias
$isAdmin = ([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$bytes = ([Net.IPAddress]::Parse($Address)).GetAddressBytes()
for ($i=0; $i -lt 4; $i++) {
    $bits = [Math]::Min(8,[Math]::Max(0,$ip.PrefixLength-$i*8))
    $bytes[$i] = $bytes[$i] -band ((255 -shl (8-$bits)) -band 255)
}
$subnet = ($bytes -join '.') + '/' + $ip.PrefixLength
$scope = @($programPath.ToLowerInvariant(),$interfaceAlias.ToLowerInvariant(),$subnet,[string]$Port) -join '|'
$hash = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($scope))
$ruleName = 'naadan-ai-phone-' + ([BitConverter]::ToString($hash).Replace('-','')).Substring(0,16).ToLowerInvariant()

function Exclude-Port($ports) {
    $result = @()
    foreach ($entry in @($ports)) {
        $value = [string]$entry
        if ($value -eq 'Any') { $first=1; $last=65535 }
        elseif ($value -match '^(\d+)-(\d+)$') { $first=[int]$Matches[1]; $last=[int]$Matches[2] }
        elseif ($value -match '^\d+$') { $first=[int]$value; $last=$first }
        else { throw 'A managed or non-numeric firewall port rule needs administrator review.' }
        if ($Port -lt $first -or $Port -gt $last) { $result += $value; continue }
        if ($first -lt $Port) { $result += if ($first -eq ($Port-1)) { [string]$first } else { "$first-$($Port-1)" } }
        if ($last -gt $Port) { $result += if ($last -eq ($Port+1)) { [string]$last } else { "$($Port+1)-$last" } }
    }
    return $result
}

function Convert-IPv4Filter([string]$Value) {
    # Windows may return a CIDR filter as an equivalent dotted subnet mask.
    if ($Value -notmatch '^\d{1,3}(\.\d{1,3}){3}(/(\d{1,2}|\d{1,3}(\.\d{1,3}){3}))?$') { return $null }
    try {
        $parts = $Value.Split('/')
        $addressBytes = ([Net.IPAddress]::Parse($parts[0])).GetAddressBytes()
        [byte[]]$maskBytes = @(255,255,255,255)
        if ($parts.Count -eq 2) {
            if ($parts[1] -match '^\d+$') {
                $prefix = [int]$parts[1]
                if ($prefix -lt 0 -or $prefix -gt 32) { return $null }
                for ($i=0; $i -lt 4; $i++) {
                    $bits = [Math]::Min(8,[Math]::Max(0,$prefix-$i*8))
                    $maskBytes[$i] = (255 -shl (8-$bits)) -band 255
                }
            } else {
                $maskBytes = ([Net.IPAddress]::Parse($parts[1])).GetAddressBytes()
                $maskBits = (@($maskBytes | ForEach-Object { [Convert]::ToString($_,2).PadLeft(8,'0') }) -join '')
                if ($maskBits -notmatch '^1*0*$') { return $null }
            }
        }
        if ($addressBytes.Count -ne 4 -or $maskBytes.Count -ne 4) { return $null }
        for ($i=0; $i -lt 4; $i++) { $addressBytes[$i] = $addressBytes[$i] -band $maskBytes[$i] }
        return ($addressBytes -join '.') + '/' + ($maskBytes -join '.')
    } catch { return $null }
}

function Test-OneAddress($Actual,[string]$Expected) {
    $values = @($Actual)
    if ($values.Count -ne 1) { return $false }
    $normalized = Convert-IPv4Filter ([string]$values[0])
    return ($null -ne $normalized -and $normalized -eq (Convert-IPv4Filter $Expected))
}

function Test-OwnedAllow($Rule) {
    if ($null -eq $Rule -or @($Rule).Count -ne 1) { return $false }
    if ([string]$Rule.Direction -ne 'Inbound' -or [string]$Rule.Action -ne 'Allow' -or
            [string]$Rule.PolicyStoreSourceType -ne 'Local' -or [string]$Rule.Group -ne 'naadan.ai') { return $false }
    $profiles = @(([string]$Rule.Profile).Split(',') | ForEach-Object { $_.Trim() } | Sort-Object -Unique)
    if (($profiles -join ',') -ne 'Private,Public') { return $false }
    $appFilter = $Rule | Get-NetFirewallApplicationFilter
    $portFilter = $Rule | Get-NetFirewallPortFilter
    $addressFilter = $Rule | Get-NetFirewallAddressFilter
    $interfaceFilter = $Rule | Get-NetFirewallInterfaceFilter
    return ($appFilter.Program -ieq $programPath -and [string]$portFilter.Protocol -in @('TCP','6') -and
        @($portFilter.LocalPort).Count -eq 1 -and [string]$portFilter.LocalPort -eq [string]$Port -and
        @($portFilter.RemotePort).Count -eq 1 -and [string]$portFilter.RemotePort -eq 'Any' -and
        @($addressFilter.LocalAddress).Count -eq 1 -and [string]$addressFilter.LocalAddress -eq 'Any' -and
        @($interfaceFilter.InterfaceAlias).Count -eq 1 -and [string]$interfaceFilter.InterfaceAlias -ieq $interfaceAlias -and
        (Test-OneAddress $addressFilter.RemoteAddress $subnet))
}

function Get-AppBlocks {
    $found = @()
    Get-NetFirewallRule -Enabled True -Direction Inbound -Action Block | ForEach-Object {
        $rule = $_
        $application = $rule | Get-NetFirewallApplicationFilter
        if ($application.Program -ine $programPath) { return }
        $filter = $rule | Get-NetFirewallPortFilter
        if ([string]$filter.Protocol -notin @('TCP','6','Any','256')) { return }
        $original = @($filter.LocalPort)
        $remaining = @(Exclude-Port $original)
        if (($original -join ',') -eq ($remaining -join ',')) { return }
        $found += [pscustomobject]@{Name=$rule.Name;Ports=$original;Remaining=$remaining;Protocol=[string]$filter.Protocol;Profile=[string]$rule.Profile;Source=[string]$rule.PolicyStoreSourceType}
    }
    return $found
}

$backup = $null
$created = $false
$allowWasEnabled = $null
$changed = @()
try {
    $blocks = @(Get-AppBlocks)
    $allow = Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
    if ($Action -eq 'Repair') {
        if (-not $isAdmin) { throw 'Windows administrator approval is required to repair this app-specific firewall rule.' }
        if (-not (Test-Path -LiteralPath $programPath)) { throw 'The naadan.ai runtime could not be found.' }
        if ($category -notin @('Private','Public') -or -not $interfaceAlias) { throw 'This network needs its administrator to allow the phone connection.' }
        foreach ($block in $blocks) {
            if ($block.Source -ne 'Local' -or $block.Protocol -notin @('TCP','6') -or $block.Profile -notin @('Public','Private','Private, Public','Public, Private')) {
                throw 'A managed or broad firewall block requires administrator review; it was left unchanged.'
            }
        }
        $backupFolder = if ($OutputPath) { [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($OutputPath)) } else { Join-Path $projectRoot 'data\phone-network' }
        New-Item -ItemType Directory -Path $backupFolder -Force | Out-Null
        $backup = Join-Path $backupFolder (([Guid]::NewGuid().ToString()) + '.json')
        @{Program=$programPath;Interface=$interfaceAlias;Address=$Address;Port=$Port;Subnet=$subnet;Blocks=$blocks;AllowRule=$ruleName} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $backup -Encoding utf8
        if (-not $allow) {
            New-NetFirewallRule -Name $ruleName -DisplayName 'naadan.ai phone (local Wi-Fi only)' -Group 'naadan.ai' -Direction Inbound -Action Allow -Program $programPath -Protocol TCP -LocalPort $Port -LocalAddress Any -InterfaceAlias $interfaceAlias -RemoteAddress $subnet -Profile Private,Public | Out-Null
            $created = $true
        } else {
            # An existing task-owned rule is accepted only if its filters still match.
            if (-not (Test-OwnedAllow $allow)) {
                throw 'The saved app firewall rule was changed. It was left unchanged for administrator review.'
            }
            $allowWasEnabled = [string]$allow.Enabled -eq 'True'
            Enable-NetFirewallRule -Name $ruleName
        }
        foreach ($block in $blocks) {
            $changed += $block
            if ($block.Remaining.Count) { Get-NetFirewallRule -Name $block.Name | Get-NetFirewallPortFilter | Set-NetFirewallPortFilter -LocalPort $block.Remaining | Out-Null }
            else { Disable-NetFirewallRule -Name $block.Name }
        }
        $blocks = @(Get-AppBlocks)
        $allow = Get-NetFirewallRule -Name $ruleName -ErrorAction Stop
    }
    $allowValid = Test-OwnedAllow $allow
    $allowEnabled = ($allowValid -and [string]$allow.Enabled -eq 'True')
    $result = @{ok=$true;address=$Address;interface=$interfaceAlias;subnet=$subnet;profile=$category;port=$Port;administrator=$isAdmin;blocked=($blocks.Count -gt 0);allow_rule=$allowEnabled;allow_rule_valid=$allowValid;repair_needed=($blocks.Count -gt 0 -or -not $allowEnabled);changes=@($blocks | Select-Object Name,Ports,Remaining,Profile);backup=$backup}
} catch {
    foreach ($block in $changed) {
        try { Get-NetFirewallRule -Name $block.Name | Get-NetFirewallPortFilter | Set-NetFirewallPortFilter -LocalPort $block.Ports | Out-Null; Enable-NetFirewallRule -Name $block.Name } catch { }
    }
    if ($created) { Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue }
    elseif ($allowWasEnabled -eq $false) { Disable-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue }
    $result = @{ok=$false;error=$_.Exception.Message;address=$Address;port=$Port;backup=$backup}
}
$json = $result | ConvertTo-Json -Depth 7 -Compress
if ($OutputPath) { [IO.File]::WriteAllText([IO.Path]::GetFullPath($OutputPath),$json,[Text.UTF8Encoding]::new($false)) }
$json
if (-not $result.ok) { exit 1 }
