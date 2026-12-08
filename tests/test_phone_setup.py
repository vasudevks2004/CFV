import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from local_foundry.config import Config
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.phone_setup import MobileSetup
from local_foundry.storage import Store


@pytest.fixture
def setup(qtbot, tmp_path):
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "foundry.sqlite3")
    bridge = MobileBridge(object(), store, config)
    bridge.start("127.0.0.1", 0)
    dialog = MobileSetup(bridge, tmp_path)
    qtbot.addWidget(dialog)
    yield dialog, bridge
    bridge.close()
    dialog.close()
    store.close()


def test_setup_does_not_claim_phone_connected_before_authentication(setup, qtbot):
    dialog, bridge = setup
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert dialog.network["service_ok"]
    assert bridge.store.setting("phone_connection")["host"] == "127.0.0.1"
    assert dialog.copy.isEnabled()
    assert "Ready to connect" in dialog.status.text()
    assert bridge.last_seen is None
    bridge.note_phone_seen()
    dialog.refresh()
    assert "Phone connected" in dialog.status.text()
    dialog.stop()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert bridge.store.setting("phone_connection") is None
    assert not bridge.running


def test_blocked_connection_has_repair_and_requires_successful_recheck(setup, qtbot, monkeypatch):
    dialog, bridge = setup
    states = iter(
        [
            {"ok": True, "blocked": True, "repair_needed": True},
            {"ok": True, "blocked": False, "repair_needed": False},
        ]
    )
    monkeypatch.setattr("local_foundry.phone_setup.inspect_network", lambda *args: next(states))
    monkeypatch.setattr("local_foundry.phone_setup.repair_network", lambda *args: {"ok": True})
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert not dialog.copy.isEnabled()
    assert not dialog.repair.isHidden()
    assert "Windows is blocking" in dialog.status.text()
    dialog.fix()
    qtbot.waitUntil(
        lambda: not dialog.busy and dialog.network.get("service_ok") and not dialog.network.get("blocked")
    )
    assert dialog.copy.isEnabled()
    assert dialog.repair.isHidden()
    assert bridge.last_seen is None


def test_changed_listener_requires_its_own_successful_check(setup, qtbot):
    dialog, bridge = setup
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    previous = bridge.info
    assert dialog.copy.isEnabled()
    bridge.stop()
    current = bridge.start("127.0.0.1", 0)
    assert current.url != previous.url
    dialog.refresh()
    assert not dialog.copy.isEnabled()
    assert dialog.qr.pixmap().isNull()
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert dialog.copy.isEnabled()
    assert dialog.network["checked_url"] == current.url


def test_denied_windows_repair_stays_actionable(setup, qtbot, monkeypatch):
    dialog, bridge = setup
    monkeypatch.setattr(
        "local_foundry.phone_setup.inspect_network", lambda *args: {"ok": True, "blocked": True}
    )
    monkeypatch.setattr(
        "local_foundry.phone_setup.repair_network",
        lambda *args: {"ok": False, "error": "Windows permission was not granted."},
    )
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    dialog.fix()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert not dialog.copy.isEnabled()
    assert not dialog.repair.isHidden()
    assert "permission" in dialog.status.text()


@pytest.mark.parametrize(
    "result",
    [
        {"ok": True, "blocked": False, "repair_needed": True},
        {"ok": False, "error": "Check your Wi-Fi and try again."},
    ],
)
def test_incomplete_network_setup_never_claims_ready(setup, qtbot, monkeypatch, result):
    dialog, bridge = setup
    assert not dialog.copy.isEnabled()
    monkeypatch.setattr("local_foundry.phone_setup.inspect_network", lambda *args: result)
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert not dialog.copy.isEnabled()
    assert dialog.qr.pixmap().isNull()
    assert "Ready" not in dialog.status.text()


@pytest.mark.parametrize(
    "port,ports,expected",
    [
        (8765, ["Any"], ["1-8764", "8766-65535"]),
        (8765, ["8765"], []),
        (8765, ["80", "443"], ["80", "443"]),
        (8765, ["8764-8766"], ["8764", "8766"]),
        (65535, ["Any"], ["1-65534"]),
    ],
)
def test_firewall_port_exception_preserves_every_other_blocked_port(port, ports, expected):
    powershell = shutil.which("pwsh.exe")
    if powershell is None:
        pytest.skip("PowerShell is not installed")
    source = (Path(__file__).resolve().parents[1] / "scripts/phone-network.ps1").read_text()
    function = re.search(r"(?ms)^function Exclude-Port.*?^}", source).group()
    values = ",".join("'" + value + "'" for value in ports)
    command = (
        f"$Port={port};\n{function}\n$result=@(Exclude-Port @({values})); "
        "ConvertTo-Json -InputObject $result -Compress"
    )
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    result = subprocess.run(  # noqa: S603
        [powershell, "-NoProfile", "-Command", command], capture_output=True, text=True, check=True
    )
    assert json.loads(result.stdout) == expected
