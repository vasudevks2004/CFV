from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from local_foundry.phone_maintenance_ui import build_maintenance, refresh_maintenance
from local_foundry.phone_models import ConnectionInfo

if TYPE_CHECKING:
    from local_foundry.phone_setup import MobileSetup

PHONE_RECENTLY_SEEN_SECONDS = 60


def build_setup(self: MobileSetup, root: Path, addresses: Callable) -> None:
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
    _header(self, layout)
    _pairing(self, layout, root)
    build_maintenance(self, layout)
    _advanced(self, layout, addresses)
    scroll.setWidget(body)
    outer.addWidget(scroll)
    self.timer = QTimer(self)
    self.timer.setInterval(2000)
    self.timer.timeout.connect(self.refresh)
    self.timer.start()
    self.refresh()


def _header(self: MobileSetup, layout: QVBoxLayout) -> None:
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


def _pairing(self: MobileSetup, layout: QVBoxLayout, root: Path) -> None:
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


def _advanced(self: MobileSetup, layout: QVBoxLayout, addresses: Callable) -> None:
    advanced_toggle = QPushButton("Advanced connection options")
    advanced_toggle.setObjectName("ghost")
    advanced_toggle.setCheckable(True)
    layout.addWidget(advanced_toggle)
    advanced = QWidget()
    advanced.hide()
    advanced_toggle.toggled.connect(advanced.setVisible)
    form = QFormLayout(advanced)
    self.host = QComboBox()
    for choice in addresses():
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
    reset = QPushButton("Forget paired phones…")
    reset.clicked.connect(self.forget)
    form.addRow(reset)
    layout.addWidget(advanced)


def caption(text: str, style: str = "muted") -> QLabel:
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(style)
    item.setWordWrap(True)
    return item


def refresh_setup(self: MobileSetup) -> None:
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
    _update_controls(self, running, info, needs_repair, verified)
    _update_status(self, running, blocked, needs_repair, verified)
    if info:
        address = info.url.split("//", 1)[1].rsplit(":", 1)[0]
        self.details.setText(
            "This address works over USB only. Choose Wi-Fi in Advanced options."
            if address == "127.0.0.1"
            else f"Using your laptop's Wi-Fi address: {address}. Keep both devices on the same Wi-Fi."
        )
    _update_qr(self, info, verified)
    refresh_maintenance(self)


def _update_controls(
    self: MobileSetup, running: bool, info: ConnectionInfo | None, needs_repair: bool, verified: bool
) -> None:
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
    if info:
        host, port = info.url.split("//", 1)[1].rsplit(":", 1)
        index = self.host.findData(host)
        if index < 0:
            self.host.addItem(host, host)
            index = self.host.findData(host)
        self.host.setCurrentIndex(index)
        self.port.setValue(int(port))


def _update_status(
    self: MobileSetup, running: bool, blocked: bool, needs_repair: bool, verified: bool
) -> None:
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
                "rotate": "Rotating the phone credential…",
                "renew": "Renewing the phone certificate…",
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


def _update_qr(self: MobileSetup, info: ConnectionInfo | None, verified: bool) -> None:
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
