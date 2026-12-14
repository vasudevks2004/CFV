"""Single user session, visible tray controls and optional Windows login launch."""

import hashlib
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import SIGNAL, QCoreApplication, QEventLoop, QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from local_foundry.diagnostics import log_unexpected

MIN_ACTIVATION_TIMEOUT_MS = 100
MAX_ACTIVATION_TIMEOUT_MS = 10000
MAX_ACTIVATION_MESSAGE_BYTES = 32
MAX_ACTIVATION_CLIENTS = 16


class ActivationUnconfirmed(RuntimeError):
    """An existing owner was reached, but did not confirm the requested action."""


class SingleInstance(QObject):
    show_requested = Signal()

    def __init__(self, home: Path, *, activation_timeout_ms: int = 3000) -> None:
        super().__init__()
        if not MIN_ACTIVATION_TIMEOUT_MS <= activation_timeout_ms <= MAX_ACTIVATION_TIMEOUT_MS:
            raise ValueError("Choose a bounded application activation timeout.")
        self.activation_timeout_ms = activation_timeout_ms
        self.name = "naadan-ai-" + hashlib.sha256(str(home.resolve()).casefold().encode()).hexdigest()[:24]
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.setMaxPendingConnections(16)
        self.server.newConnection.connect(self._accept)
        self._clients: dict[QLocalSocket, bytearray] = {}
        self._pending: set[QLocalSocket] = set()

    def acquire(self, *, activate: bool = True) -> bool:
        client = QLocalSocket()
        client.connectToServer(self.name)
        if client.waitForConnected(500):
            try:
                request, expected = (b"show\n", b"handled\n") if activate else (b"ping\n", b"alive\n")
                if client.write(request) != len(request):
                    raise self._unconfirmed()
                client.flush()
                reply = bytearray()
                deadline = time.monotonic() + self.activation_timeout_ms / 1000
                while time.monotonic() < deadline:
                    # Startup owns no profile data yet. This also permits two
                    # guards in one Qt process to negotiate without deadlocking.
                    QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 10)
                    reply.extend(client.readAll().data())
                    if reply == expected:
                        return False
                    if b"\n" in reply or len(reply) > MAX_ACTIVATION_MESSAGE_BYTES:
                        break
                    if client.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                        break
                    client.waitForReadyRead(min(25, max(1, int((deadline - time.monotonic()) * 1000))))
                raise self._unconfirmed()
            finally:
                client.abort()
        client.abort()
        if self.server.listen(self.name):
            return True
        # Never remove another live Windows named pipe or steal its database.
        if os.name != "nt":
            QLocalServer.removeServer(self.name)
            return self.server.listen(self.name)
        raise RuntimeError("naadan.ai is already starting. Try opening it again in a moment.")

    @staticmethod
    def _unconfirmed() -> ActivationUnconfirmed:
        return ActivationUnconfirmed(
            "naadan.ai is already running, but its window did not respond. "
            "Wait a moment and try the shortcut again, or use the naadan.ai tray icon. "
            "No additional copy was started and your chats were left unchanged."
        )

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            if client is None:
                continue
            client.setParent(self)
            if len(self._clients) >= MAX_ACTIVATION_CLIENTS:
                client.abort()
                client.deleteLater()
                continue
            self._clients[client] = bytearray()
            client.readyRead.connect(lambda socket=client: self._read(socket))
            client.disconnected.connect(lambda socket=client: self._disconnected(socket))
            timer = QTimer(client)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda socket=client: self._drop(socket))
            timer.start(5000)
            self._read(client)

    def _read(self, client: QLocalSocket) -> None:
        content = self._clients.get(client)
        if content is None:
            return
        if client.bytesAvailable():
            content.extend(client.read(33).data())
        if len(content) > MAX_ACTIVATION_MESSAGE_BYTES:
            self._drop(client)
        elif b"\n" in content:
            if content == b"ping\n":
                self._ack(client, b"alive\n")
            elif content == b"show\n":
                self._pending.add(client)
                self.window_ready()
            else:
                self._drop(client)

    def window_ready(self) -> None:
        """Drain any requests accepted while the main window was being built.

        Call after connecting show_requested to the ready window. Requests are
        acknowledged only after the owning Qt thread handles the show signal;
        a successful pipe connection alone never claims the window reopened.
        """
        if not self.receivers(SIGNAL("show_requested()")):
            return
        for client in tuple(self._pending):
            if client in self._clients:
                self._pending.discard(client)
                self.show_requested.emit()
                self._ack(client, b"handled\n")

    def _ack(self, client: QLocalSocket, reply: bytes) -> None:
        self._clients.pop(client, None)
        self._pending.discard(client)
        if client.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            client.write(reply)
            client.flush()
            client.disconnectFromServer()
        else:
            client.deleteLater()

    def _disconnected(self, client: QLocalSocket) -> None:
        # Older app releases send show then close immediately. Consume their
        # final buffered request too; they do not participate in acknowledgement.
        self._read(client)
        self._clients.pop(client, None)
        self._pending.discard(client)
        client.deleteLater()

    def _drop(self, client: QLocalSocket) -> None:
        self._clients.pop(client, None)
        self._pending.discard(client)
        client.abort()
        client.deleteLater()


def launch_command(background: bool = False, executable: Path | None = None) -> list[str]:
    args = (
        [str(executable)]
        if executable
        else [sys.executable]
        if getattr(sys, "frozen", False)
        else [str(Path(sys.executable).with_name("pythonw.exe")), "-m", "local_foundry.desktop"]
    )
    if background:
        args.append("--background")
    return args


def login_start_enabled() -> bool:
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
        ) as key:
            return bool(winreg.QueryValueEx(key, "naadan.ai")[0])
    except FileNotFoundError as error:
        logging.getLogger(__name__).debug("event=desktop.login_absent error_type=%s", type(error).__name__)
        return False
    except OSError as error:
        log_unexpected("desktop.login_read", error)
        return False


def set_login_start(enabled: bool, executable: Path | None = None) -> None:
    if os.name != "nt":
        raise RuntimeError("Automatic login startup is available on Windows.")
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
        if enabled:
            winreg.SetValueEx(
                key, "naadan.ai", 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command(True, executable))
            )
        else:
            try:
                winreg.DeleteValue(key, "naadan.ai")
            except FileNotFoundError as error:
                logging.getLogger(__name__).debug(
                    "event=desktop.login_absent error_type=%s", type(error).__name__
                )
