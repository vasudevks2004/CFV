"""Guided phone pairing with actual network checks and recoverable trust."""

import contextlib
import time
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from local_foundry.mobile_bridge import MobileBridge
from local_foundry.phone_discovery import lan_addresses, pinned_status
from local_foundry.phone_network import inspect_network, repair_network

PHONE_RECENTLY_SEEN_SECONDS = 60


class _Signals(QObject):
    completed = Signal(str, object)


def caption(text: str, style: str = "muted") -> QLabel:
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(style)
    item.setWordWrap(True)
    return item


class MobileSetup(QDialog):
    def __init__(self, bridge: MobileBridge, root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge, self.root = bridge, root
        self.stopping = False
        self.busy = False
        self.phase = ""
        self.network: dict = {}
        self._qr_code = ""
        self.code: QPlainTextEdit
        self.signals = _Signals(self)
        self.signals.completed.connect(self._completed)
        self.setWindowTitle("Connect phone · naadan.ai")
        self.resize(540, 710)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(14)
        layout.addWidget(caption("Connect your phone", "setupTitle"))
        layout.addWidget(caption("Chat on your phone. Let your laptop do the thinking.", "welcomeSubtitle"))
        self.status = caption("Preparing your connection…", "success")
        layout.addWidget(self.status)
        self.details = caption(
            "Keep both devices on the same Wi-Fi. Phone access can continue while naadan.ai is in the tray."
        )
        layout.addWidget(self.details)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.enable = QPushButton("Prepare connection")
        self.enable.setObjectName("primary")
        self.enable.clicked.connect(self.start)
        layout.addWidget(self.enable)
        self.repair = QPushButton("Fix Windows connection")
        self.repair.setObjectName("primary")
        self.repair.clicked.connect(self.fix)
        self.repair.hide()
        layout.addWidget(self.repair)
        self.permission = caption(
            "Windows may ask for administrator permission. This only allows "
            "naadan.ai's phone port from your Wi-Fi subnet."
        )
        self.permission.hide()
        layout.addWidget(self.permission)
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.qr)
        instructions = QFrame()
        instructions.setObjectName("setupCard")
        steps = QVBoxLayout(instructions)
        steps.setSpacing(10)
        for number, title, detail in [
            ("1", "Open naadan.ai on your phone", "Use the latest Android installer below."),
            (
                "2",
                "Connect your laptop",
                "Scan this QR with your camera, or open Connect in the phone app and paste the copied code.",
            ),
        ]:
            row = QHBoxLayout()
            badge = caption(number, "stepNumber")
            badge.setFixedSize(26, 26)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            column = QVBoxLayout()
            column.setSpacing(3)
            column.addWidget(caption(title, "pageTitle"))
            column.addWidget(caption(detail))
            row.addLayout(column, 1)
            steps.addLayout(row)
        layout.addWidget(instructions)
        self.copy = QPushButton("Copy connection code")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.code.toPlainText()))
        layout.addWidget(self.copy)
        installer = QPushButton("Open Android installer")
        installer.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(root / "dist"))))
        layout.addWidget(installer)
        advanced_toggle = QPushButton("Advanced connection options")
        advanced_toggle.setObjectName("ghost")
        advanced_toggle.setCheckable(True)
        layout.addWidget(advanced_toggle)
        advanced = QWidget()
        advanced.hide()
        advanced_toggle.toggled.connect(advanced.setVisible)
        form = QFormLayout(advanced)
        self.host = QComboBox()
        for choice in lan_addresses():
            self.host.addItem(f"{choice.interface} · {choice.address}", choice.address)
        self.host.addItem("USB / laptop-only testing", "127.0.0.1")
        form.addRow("Laptop connection", self.host)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(8765)
        form.addRow("Port", self.port)
        self.code = QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setMaximumHeight(70)
        form.addRow("Connection code", self.code)
        self.disable = QPushButton("Pause phone access")
        self.disable.clicked.connect(self.stop)
        form.addRow(self.disable)
        reset = QPushButton("Forget paired phones…")
        reset.clicked.connect(self.forget)
        form.addRow(reset)
        layout.addWidget(advanced)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def _work(self, action: str, operation: Callable[[], dict]) -> None:
        if self.busy:
            return
        self.busy = True
        self.phase = action
        self.refresh()

        def run() -> None:
            try:
                result = operation()
            except Exception:
                result = {
                    "ok": False,
                    "error": "Could not complete the connection check. Check your Wi-Fi and try again.",
                }
            with contextlib.suppress(RuntimeError):
                self.signals.completed.emit(action, result)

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
        if action in {"stop", "reset"} and result.get("ok"):
            self.bridge.store.set_setting("phone_connection", None)
        self.refresh()
        if action == "repair" and result.get("ok"):
            self.start()

    def refresh(self) -> None:
        running = self.bridge.running
        info = self.bridge.info
        blocked = self.network.get("blocked", False)
        needs_repair = blocked or self.network.get("repair_needed", False)
        verified = bool(
            info
            and self.network.get("checked_url") == info.url
            and self.network.get("ok")
            and self.network.get("service_ok")
            and not needs_repair
        )
        self.progress.setVisible(self.busy)
        self.enable.setVisible(not running)
        self.enable.setEnabled(not self.busy)
        self.disable.setEnabled(running and not self.busy)
        self.host.setEnabled(not running and not self.busy)
        self.port.setEnabled(not running and not self.busy)
        self.copy.setEnabled(running and verified and not self.busy)
        self.repair.setVisible(running and needs_repair)
        self.repair.setEnabled(not self.busy)
        self.permission.setVisible(running and needs_repair)
        self.code.setPlainText(info.pairing_code if info else "")
        style = "problem" if needs_repair or self.network.get("ok") is False else "success"
        if self.status.objectName() != style:
            self.status.setObjectName(style)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
        if self.busy:
            self.status.setText(
                {
                    "repair": "Waiting for Windows permission, then repairing this connection…",
                    "stop": "Pausing phone access…",
                    "reset": "Forgetting paired phones…",
                }.get(self.phase, "Checking your connection…")
            )
        elif self.network.get("ok") is False:
            self.status.setText(self.network.get("error", "The connection needs attention."))
        elif blocked:
            self.status.setText("Windows is blocking phone access. Choose Fix Windows connection.")
        elif needs_repair:
            self.status.setText("Windows needs to allow phone access. Choose Fix Windows connection.")
        elif running and not verified:
            self.status.setText("Connection check needed. Close and reopen Connect phone to try again.")
        elif running and self.bridge.last_seen:
            checked = datetime.fromtimestamp(self.bridge.last_seen).strftime("%H:%M")
            state = (
                "Phone connected"
                if time.time() - self.bridge.last_seen < PHONE_RECENTLY_SEEN_SECONDS
                else "Ready · phone last seen"
            )
            self.status.setText(f"{state} · last checked {checked}")
        elif running:
            self.status.setText("Ready to connect your phone")
        else:
            self.status.setText("Phone access is paused")
        if info:
            address = info.url.split("//", 1)[1].rsplit(":", 1)[0]
            self.details.setText(
                "This address works over USB only. Choose Wi-Fi in Advanced options."
                if address == "127.0.0.1"
                else f"Using your laptop's Wi-Fi address: {address}. Keep both devices on the same Wi-Fi."
            )
        if info and verified and self._qr_code != info.pairing_code:
            import qrcode
            from qrcode.image.svg import SvgPathImage

            output = BytesIO()
            qrcode.make(
                "naadan://pair?data=" + info.pairing_code.removeprefix("NAADAN1:"),
                image_factory=SvgPathImage,
                border=4,
            ).save(output)
            pixmap = QPixmap(224, 224)
            pixmap.fill(Qt.GlobalColor.white)
            painter = QPainter(pixmap)
            QSvgRenderer(output.getvalue()).render(painter)
            painter.end()
            self.qr.setPixmap(pixmap)
            self._qr_code = info.pairing_code
        elif not verified:
            self.qr.clear()
            self._qr_code = ""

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
