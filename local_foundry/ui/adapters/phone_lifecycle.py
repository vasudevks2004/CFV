"""Phone Lifecycle widget interactions; domain decisions live in controllers."""

from __future__ import annotations

from threading import Thread
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from local_foundry.branding import APP_ICON, WINDOW_NAME
from local_foundry.config import ROOT
from local_foundry.diagnostics import log_unexpected
from local_foundry.mobile_setup import MobileSetup
from local_foundry.ui.phone_certificate_notice import check_certificate

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def check_phone_certificate(window: MainWindow) -> None:
    check_certificate(window)


def check_phone_network(window: MainWindow) -> None:
    if (
        window.closing
        or window._restore_in_progress
        or window._phone_rebinding
        or (window.phone_dialog and window.phone_dialog.busy)
    ):
        return
    if not window.mobile.info:
        window.restore_phone_access()
        return
    host = window.mobile.info.url.split("//", 1)[1].rsplit(":", 1)[0]
    if host == "127.0.0.1":
        return
    address = window._preferred_address(host)
    if not address or address == host:
        return
    window._phone_rebinding = True

    def rebound() -> None:
        try:
            window.mobile.rebind(address)
            error = ""
        except Exception as failure:
            log_unexpected("ui.phone.rebind", failure)
            error = "Phone reconnection needs attention. Open Connect phone to check the current Wi-Fi."
            if not window.closing:
                window.signals.maintenance.emit(
                    "Phone reconnection needs attention. Open Connect phone to check the current Wi-Fi."
                )
        if not window.closing:
            window.signals.phone_rebound.emit(error)

    Thread(target=rebound, daemon=True).start()


def phone_rebound(window: MainWindow, error: str) -> None:
    window._phone_rebinding = False
    if error:
        window.statusBar().showMessage(error, 15000)
        return
    info = window.mobile.info
    if info:
        host, port = info.url.split("//", 1)[1].rsplit(":", 1)
        window.store.set_setting("phone_connection", {"host": host, "port": int(port)})
    if window.phone_dialog is None:
        window.phone_dialog = MobileSetup(window.mobile, ROOT, window)
    window.phone_dialog.start()


def install_tray(window: MainWindow) -> None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return
    window.tray = QSystemTrayIcon(QIcon(str(APP_ICON)), window)
    window.tray.setToolTip(f"{WINDOW_NAME} · local assistant")
    menu = QMenu(window)
    menu.addAction(f"Open {WINDOW_NAME}", window.show_from_tray)
    menu.addAction("Connect phone", window.show_phone_setup)
    menu.addAction("Pause phone access", window.pause_phone_access)
    menu.addSeparator()
    menu.addAction(f"Quit {WINDOW_NAME}", window.quit_application)
    window.tray.setContextMenu(menu)
    window.tray.messageClicked.connect(window.show_from_tray)
    window.tray.activated.connect(
        lambda reason: (
            window.show_from_tray()
            if reason
            in {QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick}
            else None
        )
    )
    window.tray.show()


def show_from_tray(window: MainWindow) -> None:
    window.showNormal()
    window.raise_()
    window.activateWindow()


def quit_application(window: MainWindow) -> None:
    window.force_quit = True
    if (window.worker and window.worker.isRunning()) or window._phone_rebinding:
        window.stop_task()
        QTimer.singleShot(250, window.quit_application)
        return
    window.close()


def quit_without_saving(window: MainWindow) -> None:
    if (
        QMessageBox.question(
            window,
            "Copy unsaved work and quit?",
            (
                "Windows could not save some work. Copy the current draft and "
                "unsaved response to your clipboard, then quit?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    values = [window.composer.toPlainText()]
    values.extend(window.assistants.unsaved())
    if window._unsaved_response:
        values.append(window._unsaved_response[1])
    QApplication.clipboard().setText("\n\n".join(value for value in values if value))
    window._discard_unsaved = True
    window._unsaved_response = None
    window.quit_application()


ACTIONS = (
    check_phone_certificate,
    check_phone_network,
    phone_rebound,
    install_tray,
    show_from_tray,
    quit_application,
    quit_without_saving,
)
