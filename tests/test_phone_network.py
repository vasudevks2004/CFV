"""Exercise firewall filter validation without invoking firewall operations."""

import base64
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


def powershell_functions(names, command):
    executable = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if executable is None:
        pytest.skip("PowerShell is not installed")
    source = (Path(__file__).resolve().parents[1] / "scripts/phone-network.ps1").read_text()
    definitions = "\n".join(
        re.search(r"(?ms)^function " + name + r"\b.*?^}", source).group() for name in names
    )
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    result = subprocess.run(  # noqa: S603
        [executable, "-NoProfile", "-NonInteractive", "-Command", definitions + "\n" + command],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize(
    "actual,expected,valid",
    [
        (["192.168.24.0/255.255.255.0"], "192.168.24.0/24", True),
        (["192.168.24.143/255.255.255.255"], "192.168.24.143", True),
        (["192.168.0.0/16"], "192.168.24.0/24", False),
        (["192.168.24.0/24", "10.0.0.0/8"], "192.168.24.0/24", False),
        (["Any"], "192.168.24.0/24", False),
        (["192.168.24.0/255.0.255.0"], "192.168.24.0/24", False),
    ],
)
def test_firewall_addresses_must_match_exact_scope(actual, expected, valid):
    encoded = base64.b64encode(json.dumps(actual).encode()).decode()
    command = (
        "$values=ConvertFrom-Json ([Text.Encoding]::UTF8.GetString("
        f"[Convert]::FromBase64String('{encoded}'))); "
    )
    command += f"ConvertTo-Json (Test-OneAddress $values '{expected}') -Compress"
    assert powershell_functions(["Convert-IPv4Filter", "Test-OneAddress"], command) is valid


@pytest.mark.parametrize(
    "change,valid",
    [
        ({}, True),
        ({"rule": {"Direction": "Outbound"}}, False),
        ({"rule": {"Profile": "Any"}}, False),
        ({"rule": {"PolicyStoreSourceType": "GroupPolicy"}}, False),
        ({"rule": {"Group": "Another app"}}, False),
        ({"port": {"Protocol": "UDP"}}, False),
        ({"port": {"LocalPort": ["8765", "8766"]}}, False),
        ({"port": {"RemotePort": "443"}}, False),
        ({"app": {"Program": "C:/other.exe"}}, False),
        ({"interface": {"InterfaceAlias": "Any"}}, False),
        ({"interface": {"InterfaceAlias": ["Wi-Fi", "Ethernet"]}}, False),
        ({"address": {"LocalAddress": "192.168.24.143"}}, False),
        ({"address": {"RemoteAddress": ["192.168.24.0/24", "10.0.0.0/8"]}}, False),
    ],
)
def test_existing_allow_rule_must_match_all_owned_filters(change, valid):
    values = {
        "rule": {
            "Direction": "Inbound",
            "Action": "Allow",
            "PolicyStoreSourceType": "Local",
            "Group": "naadan.ai",
            "Profile": "Private, Public",
        },
        "app": {"Program": "C:/naadan/pythonw.exe"},
        "port": {"Protocol": "TCP", "LocalPort": "8765", "RemotePort": "Any"},
        "address": {"LocalAddress": "Any", "RemoteAddress": "192.168.24.0/255.255.255.0"},
        "interface": {"InterfaceAlias": "Wi-Fi"},
    }
    for section, updates in change.items():
        values[section].update(updates)
    encoded = base64.b64encode(json.dumps(values).encode()).decode()
    command = (
        "$data=ConvertFrom-Json ([Text.Encoding]::UTF8.GetString("
        f"[Convert]::FromBase64String('{encoded}')));\n"
    )
    command += """
$programPath='C:/naadan/pythonw.exe'; $Address='192.168.24.143'; $subnet='192.168.24.0/24'
$Port=8765; $interfaceAlias='Wi-Fi'
function Get-NetFirewallApplicationFilter { param([Parameter(ValueFromPipeline)]$Rule) process { $data.app } }
function Get-NetFirewallPortFilter { param([Parameter(ValueFromPipeline)]$Rule) process { $data.port } }
function Get-NetFirewallAddressFilter { param([Parameter(ValueFromPipeline)]$Rule) process { $data.address } }
function Get-NetFirewallInterfaceFilter {
    param([Parameter(ValueFromPipeline)]$Rule) process { $data.interface }
}
ConvertTo-Json (Test-OwnedAllow $data.rule) -Compress
"""
    assert (
        powershell_functions(["Convert-IPv4Filter", "Test-OneAddress", "Test-OwnedAllow"], command) is valid
    )
