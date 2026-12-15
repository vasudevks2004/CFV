"""Stable application entry points over the composed desktop shell."""

import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from types import TracebackType

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from local_foundry.branding import APP_ICON, APP_NAME, WINDOW_NAME, configure_windows_identity
from local_foundry.config import Config
from local_foundry.data_recovery import RecoveryCancelled
from local_foundry.desktop_lifecycle import ActivationUnconfirmed, SingleInstance
from local_foundry.diagnostics import log_unexpected, safe_ui_failure
from local_foundry.phone_discovery import preferred_address
from local_foundry.plugins import PluginManager
from local_foundry.telemetry import sample
from local_foundry.theme import load_fonts
from local_foundry.ui.main_window import MainWindow
from local_foundry.ui.workers import JobWorker, Signals

__all__ = [
    "Window",
    "MainWindow",
    "JobWorker",
    "Signals",
    "PluginManager",
    "sample",
    "preferred_address",
    "datetime",
    "time",
    "Qt",
    "QFileDialog",
    "QMessageBox",
    "QDesktopServices",
    "subprocess",
    "main",
]


class Window(MainWindow):
    """Compatibility name; application behavior is composed by MainWindow."""

    def __init__(self, config: Config | None = None, *, background: bool = False) -> None:
        super().__init__(
            config or Config(),
            background=background,
            plugin_factory=PluginManager,
            # Preserve late lookup of the existing public sampling hook.
            sampler=lambda: sample(),  # noqa: PLW0108
            day=lambda: datetime.now(UTC).strftime("%Y-%m-%d"),
            monotonic=lambda: time.monotonic(),  # noqa: PLW0108 -- Preserve the public clock hook.
            address=lambda host: preferred_address(host),  # noqa: PLW0108 -- Preserve late address-hook lookup.
        )


def main() -> None:
    previous = sys.excepthook
    sys.excepthook = _report_exception
    try:
        _run_app()
    except (RecoveryCancelled, ActivationUnconfirmed):
        raise
    except Exception as error:
        log_unexpected("ui.application.entry", error)
        _notice(safe_ui_failure())
        raise SystemExit(1) from None
    finally:
        sys.excepthook = previous


def _report_exception(
    kind: type[BaseException], error: BaseException, traceback: TracebackType | None
) -> None:
    log_unexpected("ui.event.loop", error)
    _notice(safe_ui_failure())


def _notice(message: str) -> None:
    if QApplication.instance() is not None:
        QMessageBox.information(None, APP_NAME, message)
    else:
        print(message, file=sys.stderr)


def _run_app() -> None:
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --disable-background-networking")
    configure_windows_identity()
    app = QApplication(sys.argv)
    app.setApplicationName(WINDOW_NAME)
    app.setApplicationDisplayName(WINDOW_NAME)
    app.setOrganizationName(APP_NAME)
    app.setWindowIcon(QIcon(str(APP_ICON)))
    load_fonts()
    config = Config()
    instance = SingleInstance(config.home)
    if not instance.acquire(activate="--background" not in sys.argv):
        return
    window = Window(config, background=True)
    instance.show_requested.connect(window.show_from_tray)
    instance.window_ready()
    app.setQuitOnLastWindowClosed(window.tray is None)
    if "--background" not in sys.argv or window.tray is None:
        window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
