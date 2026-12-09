"""Phone Access widget interactions; domain decisions live in controllers."""

from __future__ import annotations

from threading import Thread
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from local_foundry.config import ROOT
from local_foundry.controllers.phone import saved_connection
from local_foundry.mobile_setup import MobileSetup

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

PRIMARY_NAV_ITEMS = 2


def restore_phone_access(window: MainWindow) -> None:
    if window.closing or window.mobile.running or window._restore_in_progress:
        return
    saved = saved_connection(window.store.setting("phone_connection"))
    if saved is None:
        return
    host, port = saved
    if host != "127.0.0.1":
        current_host = window._preferred_address(host)
        if not current_host:
            window.statusBar().showMessage("Phone access is waiting for Wi-Fi.")
            return
        host = current_host
    try:
        window.mobile.start(host, port)
        window.store.set_setting("phone_connection", {"host": host, "port": port})
    except (OSError, RuntimeError, ValueError):
        window.statusBar().showMessage(
            "Phone access needs attention. Open Connect phone to check your Wi-Fi."
        )


def show_phone_setup(window: MainWindow) -> None:
    if window.phone_dialog is None:
        window.phone_dialog = MobileSetup(window.mobile, ROOT, window)
    window.phone_dialog.refresh()
    window.phone_dialog.show()
    window.phone_dialog.raise_()
    window.phone_dialog.activateWindow()
    QTimer.singleShot(0, window.phone_dialog.prepare_if_needed)


def refresh_phone(window: MainWindow) -> None:
    if window.closing:
        return
    window.refresh_history()
    if window.conversation_id is not None and not window.store.rows(
        "SELECT id FROM conversations WHERE id=?", (window.conversation_id,)
    ):
        window.new_chat()
    desktop_busy = bool(window.worker and window.worker.isRunning())
    phone_busy = window.mobile.is_busy()
    sites_busy = window.mobile.sites.is_busy()
    site_job = window.mobile.sites.latest_job() if sites_busy else None
    saving_site = bool(
        site_job and site_job.get("persistence_pending") and site_job.get("state") != "working"
    )
    window.refresh_sites()
    if not desktop_busy:
        window.stop.setEnabled(phone_busy and not saving_site)
        window.stop.setVisible(phone_busy)
        window.send_button.setEnabled(not phone_busy)
        window.model.setEnabled(not phone_busy)
        window.plugins_page.set_busy(phone_busy)
        window.task_status.setText(
            "Saving site status…"
            if saving_site
            else "Building site…"
            if sites_busy
            else "Phone response…"
            if phone_busy
            else "Ready"
        )
    if phone_busy:
        QTimer.singleShot(250, window.refresh_phone)
    elif not desktop_busy and window.nav.currentRow() < PRIMARY_NAV_ITEMS:
        window.refresh_answer_style()
    window.refresh_restart_state()


def pause_phone_access(window: MainWindow) -> None:
    if window.is_busy() or window._phone_rebinding:
        return
    window.store.set_setting("phone_connection", None)

    def paused() -> None:
        try:
            window.mobile.stop()
            window.signals.maintenance.emit("Phone access is paused. Your pairing is saved.")
        except RuntimeError as error:
            window.signals.maintenance.emit(str(error))

    Thread(target=paused, daemon=True).start()


ACTIONS = (
    restore_phone_access,
    show_phone_setup,
    refresh_phone,
    pause_phone_access,
)
