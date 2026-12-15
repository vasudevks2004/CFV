"""Native close sequencing, with pure task-close decisions."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from local_foundry.branding import WINDOW_NAME
from local_foundry.controllers.lifecycle import task_close_decision

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def closeEvent(window: MainWindow, event: QCloseEvent) -> None:
    if _cancel_restart(window, event):
        return
    draft_saved = window.save_current_draft() if not window._discard_unsaved else True
    sites_saved = window.save_sites_drafts()
    if _hide_to_tray(window, event):
        return
    if not window._discard_unsaved and not window.assistants.flush():
        window.statusBar().showMessage("Assistants has unsaved work. Check free space before quitting.")
        window.recovery_quit_button.show()
        event.ignore()
        return
    if _protect_work(window, event, draft_saved, sites_saved) or _protect_tasks(window, event):
        return
    try:
        window.mobile.close()
    except RuntimeError as error:
        event.ignore()
        window.statusBar().showMessage(str(error))
        return
    _shutdown(window)
    _launch_restart(window)
    window.store.close()
    event.accept()
    if window.background_enabled:
        application = QApplication.instance()
        if application is not None:
            application.quit()


def _cancel_restart(window: MainWindow, event: QCloseEvent) -> bool:
    if not window._restart_command or not (
        (window.worker and window.worker.isRunning()) or window.mobile.is_busy() or window._phone_rebinding
    ):
        return False
    window._restart_generation += 1
    window._restart_command = None
    window._restart_preparing = False
    event.ignore()
    window.force_quit = False
    window.refresh_restart_state()
    return True


def _hide_to_tray(window: MainWindow, event: QCloseEvent) -> bool:
    if not (
        window.background_enabled
        and window.tray is not None
        and not window.force_quit
        and window.store.setting("background_enabled", True)
    ):
        return False
    window.hide()
    event.ignore()
    window.tray.showMessage(
        f"{WINDOW_NAME} is still running",
        "Phone access stays available. Use the tray menu to quit.",
        QSystemTrayIcon.MessageIcon.Information,
        3000,
    )
    return True


def _protect_work(window: MainWindow, event: QCloseEvent, draft_saved: bool, sites_saved: bool) -> bool:
    if not sites_saved:
        message = "Your Sites draft is not saved yet. Keep this window open and check free disk space."
    elif not window._discard_unsaved and (not draft_saved or not window.retry_unsaved_response()):
        message = (
            "A response has not been saved. Free disk space or copy the visible response before quitting."
        )
    else:
        return False
    event.ignore()
    window.statusBar().showMessage(message, 15000)
    return True


def _protect_tasks(window: MainWindow, event: QCloseEvent) -> bool:
    decision = task_close_decision(
        bool(window.worker and window.worker.isRunning()),
        window._phone_rebinding,
        bool(window.phone_dialog and window.phone_dialog.stopping),
    )
    messages = {
        "phone_rebinding": "Finishing phone reconnection. Quit will be available in a moment.",
        "stop_worker": "Stopping. Close again after the task has ended.",
        "phone_stopping": "Phone access is stopping. Close again when it has finished.",
    }
    if decision == "close":
        return False
    if decision == "stop_worker":
        window.stop_task()
    event.ignore()
    window.statusBar().showMessage(messages[decision])
    return True


def _shutdown(window: MainWindow) -> None:
    window.closing = True
    window.reader.stop()
    window.assistants.stop()
    window.activation_timer.stop()
    window._readiness_cancel.stop()
    for timer in (
        window.stream_timer,
        window.health_timer,
        window.backup_timer,
        window.phone_timer,
        window.phone_certificate_timer,
        window.draft_timer,
    ):
        timer.stop()
    if window.tray:
        window.tray.hide()
    window.monitor_timer.stop()
    window.recipes.close()
    window.workflow.close_preview()
    if window._sites_preview is not None:
        window._sites_preview.close()
        window._sites_preview = None
    window.plugins.close()
    for thread in window._maintenance_threads:
        thread.join(timeout=5)
    window.api.client.close()


def _launch_restart(window: MainWindow) -> None:
    if not window._restart_command:
        return
    try:
        # The release monitor prepared this verified local argument array.
        subprocess.Popen(  # noqa: S603
            window._restart_command,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError as error:
        QMessageBox.information(
            window,
            "Open the installed update",
            "Your work was saved, but Windows could not open the update automatically. "
            "Open naadan.ai from your desktop shortcut.\n\n" + str(error),
        )


ACTIONS = (closeEvent,)
