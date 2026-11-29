"""Local phone pairing controls. Access stays off until explicitly enabled."""
from io import BytesIO
import ipaddress
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QObject, Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from local_foundry.mobile_bridge import MobileBridge


class _Signals(QObject):
    stopped = Signal(str)


class MobileSetup(QDialog):
    def __init__(self, bridge: MobileBridge, root: Path, parent=None) -> None:
        super().__init__(parent)
        self.bridge, self.root = bridge, root
        self.stopping = False
        self.signals = _Signals(self)
        self.signals.stopped.connect(self._stopped)
        self.setWindowTitle("naadan.ai · Phone & widgets")
        self.resize(540, 700)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)
        title = QLabel("Your workspace, on your phone.")
        title.setObjectName("title")
        title.setWordWrap(True)
        layout.addWidget(title)
        description = QLabel("Keep naadan.ai open on your laptop and connect both devices to the same Wi-Fi. "
                             "Your laptop runs the AI; the phone provides chat, history and home-screen widgets.")
        description.setObjectName("muted")
        description.setWordWrap(True)
        layout.addWidget(description)
        form = QFormLayout()
        self.host = QComboBox()
        addresses = []
        for interface in QNetworkInterface.allInterfaces():
            if not interface.flags() & QNetworkInterface.InterfaceFlag.IsUp:
                continue
            name = interface.humanReadableName()
            preferred = any(value in name.lower() for value in ("wi-fi", "wifi", "wireless", "wlan"))
            for entry in interface.addressEntries():
                try:
                    value = ipaddress.IPv4Address(entry.ip().toString())
                    if value.is_private and not (value.is_loopback or value.is_unspecified or value.is_multicast or value.is_link_local):
                        addresses.append((not preferred, name, str(value)))
                except ipaddress.AddressValueError:
                    continue
        seen = set()
        for _, name, address in sorted(addresses):
            if address not in seen:
                self.host.addItem(f"{name} · {address}", address)
                seen.add(address)
        self.host.addItem("This laptop only (USB / testing)", "127.0.0.1")
        self.host.setAccessibleName("Laptop network address")
        form.addRow("Laptop address", self.host)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(8765)
        form.addRow("Connection port", self.port)
        layout.addLayout(form)
        controls = QHBoxLayout()
        self.enable = QPushButton("Enable phone access")
        self.enable.setObjectName("primary")
        self.enable.clicked.connect(self.start)
        controls.addWidget(self.enable)
        self.disable = QPushButton("Stop phone access")
        self.disable.clicked.connect(self.stop)
        controls.addWidget(self.disable)
        layout.addLayout(controls)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.qr)
        self.code = QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setMaximumHeight(64)
        self.code.setAccessibleName("Phone connection code")
        self.code.setPlaceholderText("Enable phone access to create a connection code.")
        layout.addWidget(self.code)
        self.copy = QPushButton("Copy connection code")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.code.toPlainText()))
        layout.addWidget(self.copy)
        note = QLabel("Scan the QR with your phone camera to open the installed app, or paste the copied code "
                      "into the app's Connect screen. Enabling access again creates a new code. "
                      "Share the code only with your own phone.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        installer = QPushButton("Open Android installer folder")
        installer.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(root / "dist"))))
        layout.addWidget(installer)
        self.refresh()

    def refresh(self) -> None:
        info = self.bridge.info
        running = self.bridge.running
        self.enable.setEnabled(not running and not self.stopping)
        self.disable.setEnabled(running and not self.stopping)
        self.host.setEnabled(not running and not self.stopping)
        self.port.setEnabled(not running and not self.stopping)
        self.copy.setEnabled(running and not self.stopping)
        self.code.setPlainText(info.pairing_code if info else "")
        self.qr.clear()
        if info:
            import qrcode
            from qrcode.image.svg import SvgPathImage
            data = "naadan://pair?data=" + info.pairing_code.removeprefix("NAADAN1:")
            output = BytesIO()
            qrcode.make(data, image_factory=SvgPathImage, border=4).save(output)
            pixmap = QPixmap(210, 210)
            pixmap.fill(Qt.GlobalColor.white)
            painter = QPainter(pixmap)
            QSvgRenderer(output.getvalue()).render(painter)
            painter.end()
            self.qr.setPixmap(pixmap)
            self.status.setText(f"Phone access is enabled at {info.url}. "
                                "The connection is encrypted and paired to this laptop.")
        elif not self.stopping:
            self.status.setText("Phone access is off. Enable it when you want to connect your phone.")

    def start(self) -> None:
        try:
            self.bridge.start(self.host.currentData(), self.port.value())
            self.refresh()
        except (OSError, RuntimeError, ValueError):
            self.status.setText("Could not enable phone access. Choose this laptop's Wi-Fi address and an unused port.")

    def stop(self) -> None:
        if self.stopping:
            return
        self.stopping = True
        self.refresh()
        self.status.setText("Stopping phone access and any phone response…")
        def work():
            error = ""
            try:
                self.bridge.stop()
            except RuntimeError as exc:
                error = str(exc)
            self.signals.stopped.emit(error)
        Thread(target=work, name="naadan-phone-disable", daemon=True).start()

    def _stopped(self, error: str) -> None:
        self.stopping = False
        self.refresh()
        if error:
            self.status.setText(error)
