"""Guided phone pairing with actual network checks and recoverable trust."""

from collections.abc import Callable
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QWidget,
)

from local_foundry.diagnostics import log_unexpected
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.phone_connection_worker import run_connection_check
from local_foundry.phone_discovery import lan_addresses, pinned_status
from local_foundry.phone_identity_maintenance import CertificateStatus
from local_foundry.phone_maintenance_ui import completed_maintenance, renew_certificate, rotate_credential
from local_foundry.phone_network import inspect_network, repair_network
from local_foundry.phone_setup_widgets import build_setup, refresh_setup
from local_foundry.phone_setup_widgets import caption as caption  # noqa: PLC0414

PHONE_RECENTLY_SEEN_SECONDS = 60


class _Signals(QObject):
    completed = Signal(str, object)


class MobileSetup(QDialog):
    status: QLabel
    details: QLabel
    progress: QProgressBar
    enable: QPushButton
    repair: QPushButton
    permission: QLabel
    qr: QLabel
    copy: QPushButton
    host: QComboBox
    port: QSpinBox
    code: QPlainTextEdit
    disable: QPushButton
    timer: QTimer
    certificate_notice: QLabel
    maintenance_notice: QLabel
    rotate_button: QPushButton
    renew_button: QPushButton

    def __init__(self, bridge: MobileBridge, root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge, self.root = bridge, root
        self.stopping = False
        self.busy = False
        self.phase = ""
        self.network: dict = {}
        self._qr_code = ""
        self._certificate_check_at = 0.0
        self._certificate_status: CertificateStatus | None = None
        self._certificate_error = ""
        self._maintenance_notice = ""
        self.code: QPlainTextEdit
        self.signals = _Signals(self)
        self.signals.completed.connect(self._completed)
        build_setup(self, root, lan_addresses)

    def _work(self, action: str, operation: Callable[[], dict]) -> None:
        if self.busy:
            return
        self.busy = True
        self.phase = action
        self.refresh()

        def run() -> None:
            result = run_connection_check(operation)
            try:
                self.signals.completed.emit(action, result)
            except RuntimeError as exc:
                log_unexpected("phone.connection_dialog_closed", exc)

        Thread(target=run, name="naadan-phone-check", daemon=True).start()

    def prepare_if_needed(self) -> None:
        if not self.busy and not self.stopping:
            self.start()

    def start(self) -> None:
        if self.busy:
            return
        if not self.bridge.running:
            selected = self.host.currentData()
            self.host.clear()
            for choice in lan_addresses():
                self.host.addItem(f"{choice.interface} · {choice.address}", choice.address)
            self.host.addItem("USB / laptop-only testing", "127.0.0.1")
            selected_index = self.host.findData(selected)
            if selected_index >= 0:
                self.host.setCurrentIndex(selected_index)
            try:
                self.bridge.start(self.host.currentData(), self.port.value())
                self._certificate_check_at = 0
            except (OSError, RuntimeError, ValueError) as exc:
                self.network = {"ok": False, "error": str(exc)}
                self.refresh()
                return
        info = self.bridge.info
        if info is None:
            return
        address = info.url.split("//", 1)[1].rsplit(":", 1)[0]
        port = int(info.url.rsplit(":", 1)[1])
        self.bridge.store.set_setting("phone_connection", {"host": address, "port": port})

        def check() -> dict:
            import base64
            import json

            token = json.loads(base64.urlsafe_b64decode(info.pairing_code.split(":", 1)[1] + "=="))["token"]
            pinned_status(info.url, token, info.fingerprint, self.bridge.config.home / "mobile/cert.pem")
            result = inspect_network(self.root, address, port)
            result["service_ok"] = True
            result["checked_url"] = info.url
            return result

        self._work("inspect", check)

    def fix(self) -> None:
        if self.bridge.info is None or self.busy:
            return
        info = self.bridge.info
        address = info.url.split("//", 1)[1].rsplit(":", 1)[0]
        port = int(info.url.rsplit(":", 1)[1])
        self._work("repair", lambda: repair_network(self.root, address, port))

    def _completed(self, action: str, result: dict) -> None:
        self.busy = False
        self.stopping = False
        if action == "repair" and not result.get("ok"):
            result = {**self.network, **result, "repair_needed": True}
        self.network = result
        if action in {"rotate", "renew"} and result.get("ok"):
            completed_maintenance(self, action)
        if action in {"stop", "reset"} and result.get("ok"):
            self.bridge.store.set_setting("phone_connection", None)
        if action == "reset" and result.get("ok"):
            self._certificate_check_at = 0
            self._maintenance_notice = ""
        self.refresh()
        if action in {"repair", "rotate", "renew"} and result.get("ok"):
            self.start()

    def rotate_credential(self) -> None:
        rotate_credential(self)

    def renew_certificate(self) -> None:
        renew_certificate(self)

    def refresh(self) -> None:
        refresh_setup(self)

    def stop(self) -> None:
        if self.busy:
            return
        self.stopping = True

        def pause() -> dict:
            self.bridge.stop()
            return {"ok": True}

        self._work("stop", pause)

    def forget(self) -> None:
        if self.busy:
            return
        if (
            QMessageBox.question(
                self,
                "Forget paired phones?",
                "Your phones will need a new connection code.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.stopping = True

        def reset() -> dict:
            self.bridge.stop()
            self.bridge.reset_pairing()
            return {"ok": True}

        self._work("reset", reset)
