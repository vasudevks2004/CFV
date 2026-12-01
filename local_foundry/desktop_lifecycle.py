"""Single user session, visible tray controls and optional Windows login launch."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    show_requested = Signal()

    def __init__(self, home: Path):
        super().__init__()
        self.name = 'naadan-ai-' + hashlib.sha256(str(home.resolve()).casefold().encode()).hexdigest()[:24]
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept)

    def acquire(self) -> bool:
        client = QLocalSocket()
        client.connectToServer(self.name)
        if client.waitForConnected(500):
            client.write(b'show\n')
            client.waitForBytesWritten(500)
            client.disconnectFromServer()
            return False
        if self.server.listen(self.name):
            return True
        # Never remove another live Windows named pipe or steal its database.
        if os.name != 'nt':
            QLocalServer.removeServer(self.name)
            return self.server.listen(self.name)
        raise RuntimeError('naadan.ai is already starting. Try opening it again in a moment.')

    def _accept(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            client.disconnectFromServer()
            client.deleteLater()
            self.show_requested.emit()


def launch_command(background: bool = False, executable: Path | None = None) -> list[str]:
    args = [str(executable)] if executable else [sys.executable] if getattr(sys, 'frozen', False) else [str(Path(sys.executable).with_name('pythonw.exe')),
                                                               '-m', 'local_foundry.desktop']
    if background:
        args.append('--background')
    return args


def login_start_enabled() -> bool:
    if os.name != 'nt':
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
            return bool(winreg.QueryValueEx(key, 'naadan.ai')[0])
    except FileNotFoundError:
        return False


def set_login_start(enabled: bool, executable: Path | None = None) -> None:
    if os.name != 'nt':
        raise RuntimeError('Automatic login startup is available on Windows.')
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
        if enabled:
            winreg.SetValueEx(key, 'naadan.ai', 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command(True, executable)))
        else:
            try:
                winreg.DeleteValue(key, 'naadan.ai')
            except FileNotFoundError:
                pass
