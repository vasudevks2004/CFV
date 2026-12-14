"""Temporary-profile Qt checks for explicit phone credential/certificate actions."""

import time
from datetime import timedelta

import pytest
from PySide6.QtWidgets import QMessageBox

from local_foundry.config import Config
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.phone_setup import MobileSetup
from local_foundry.storage import Store

pytest_plugins = ("tests.test_window_characterization",)


@pytest.fixture
def maintenance(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("local_foundry.phone_setup.lan_addresses", lambda: [])
    monkeypatch.setattr("local_foundry.phone_setup.pinned_status", lambda *args: None)
    monkeypatch.setattr("local_foundry.phone_setup.inspect_network", lambda *args: {"ok": True})
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "foundry.sqlite3")
    bridge = MobileBridge(object(), store, config)
    bridge.start("127.0.0.1", 0)
    dialog = MobileSetup(bridge, tmp_path)
    qtbot.addWidget(dialog)
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    yield dialog, bridge
    dialog.timer.stop()
    dialog.close()
    bridge.close()
    store.close()


def test_credential_rotation_requires_explicit_choice(maintenance, monkeypatch):
    dialog, bridge = maintenance
    previous = bridge.info
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    dialog.rotate_button.click()
    assert bridge.info == previous
    assert not dialog.busy


def test_rotation_rechecks_connection_before_showing_new_qr(maintenance, qtbot, monkeypatch):
    dialog, bridge = maintenance
    previous = bridge.info
    certificate = (bridge.config.home / "mobile/cert.pem").read_bytes()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    dialog.rotate_button.click()
    assert dialog.stopping
    assert not dialog.copy.isEnabled()
    assert dialog.qr.pixmap().isNull()
    qtbot.waitUntil(lambda: not dialog.busy and dialog.copy.isEnabled())
    assert bridge.info.pairing_code != previous.pairing_code
    assert bridge.info.fingerprint == previous.fingerprint
    assert (bridge.config.home / "mobile/cert.pem").read_bytes() == certificate
    assert "certificate is unchanged" in dialog.maintenance_notice.text()
    assert dialog._qr_code == bridge.info.pairing_code


def test_renewal_requires_pause_and_refreshes_phone_trust_explicitly(maintenance, qtbot, monkeypatch):
    dialog, bridge = maintenance
    previous = bridge.info
    assert not dialog.renew_button.isEnabled()
    dialog.disable.click()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert not bridge.running and dialog.renew_button.isEnabled()
    assert dialog.host.currentData() == "127.0.0.1"
    assert dialog.port.value() == int(previous.url.rsplit(":", 1)[1])
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    dialog.renew_button.click()
    assert dialog.stopping
    qtbot.waitUntil(lambda: not dialog.busy and dialog.copy.isEnabled())
    assert bridge.info.fingerprint != previous.fingerprint
    assert bridge.info.pairing_code != previous.pairing_code
    assert "trust the new certificate" in dialog.maintenance_notice.text()
    assert not bridge.identity.certificate_status().renewal_due


def test_failed_rotation_keeps_old_identity_and_hides_unverified_code(maintenance, qtbot, monkeypatch):
    dialog, bridge = maintenance
    previous = bridge.info
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)

    def fail():
        raise OSError("sensitive-fixture-token-body")

    monkeypatch.setattr(bridge, "rotate_credential", fail)
    dialog.rotate_button.click()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert bridge.info == previous
    assert not dialog.copy.isEnabled() and dialog.qr.pixmap().isNull()
    assert "sensitive-fixture-token-body" not in dialog.status.text()


def test_expiring_certificate_has_actionable_notice_without_silent_rotation(maintenance, monkeypatch):
    dialog, bridge = maintenance
    previous = bridge.info
    status = bridge.identity.certificate_status()
    due = bridge.identity.certificate_status(status.expires_at - timedelta(days=30))
    monkeypatch.setattr(bridge.identity, "certificate_status", lambda: due)
    dialog._certificate_check_at = 0
    dialog.refresh()
    assert "expires in 30 days" in dialog.certificate_notice.text()
    assert "does not extend certificate validity" in dialog.certificate_notice.text()
    assert not dialog.certificate_notice.isHidden()
    assert bridge.info == previous


def test_paused_but_active_task_blocks_renewal(maintenance, qtbot, monkeypatch):
    dialog, bridge = maintenance
    dialog.disable.click()
    qtbot.waitUntil(lambda: not dialog.busy)
    with monkeypatch.context() as patch:
        patch.setattr(bridge, "is_busy", lambda: True)
        patch.setattr(QMessageBox, "question", lambda *args: pytest.fail("Active work must not be renewed"))
        dialog.refresh()
        assert not dialog.renew_button.isEnabled()
        dialog.renew_certificate()
        assert not dialog.busy


def test_newly_prepared_connection_refreshes_missing_certificate_cache(maintenance, qtbot):
    dialog, bridge = maintenance
    dialog.disable.click()
    qtbot.waitUntil(lambda: not dialog.busy)
    dialog._certificate_status = None
    dialog._certificate_check_at = time.monotonic() + 60
    dialog.start()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert dialog._certificate_status.fingerprint == bridge.info.fingerprint


def test_forgetting_pairing_clears_cached_certificate_and_migration_notice(maintenance, qtbot, monkeypatch):
    dialog, bridge = maintenance
    dialog._maintenance_notice = "Old credential rotation notice"
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    dialog.forget()
    qtbot.waitUntil(lambda: not dialog.busy)
    assert not bridge.running
    assert dialog._certificate_status is None
    assert not dialog._maintenance_notice
    assert not dialog.renew_button.isEnabled()


def test_certificate_timer_uses_registered_dispatcher_and_stops_on_close(characterized_window, monkeypatch):
    window = characterized_window()
    calls = []
    monkeypatch.setattr(window, "check_phone_certificate", lambda: calls.append("checked"))
    assert window.phone_certificate_timer.interval() == 3600000
    window.phone_certificate_timer.start()
    window.phone_certificate_timer.timeout.emit()
    assert calls == ["checked"]
    window.close()
    assert window.closing and not window.phone_certificate_timer.isActive()
