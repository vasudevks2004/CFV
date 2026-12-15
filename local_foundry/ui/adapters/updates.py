"""Updates widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import os
from threading import Thread
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from local_foundry import preview
from local_foundry.diagnostics import log_unexpected

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow
    from local_foundry.update_activation import ActivationStatus, ReleaseIdentity


def check_installed_update(window: MainWindow) -> None:
    if preview.active() or window.closing or window._activation_busy:
        return
    window._activation_busy = True

    def checked() -> None:
        try:
            status = window.activation_monitor.scan()
        except Exception as error:
            log_unexpected("ui.update.scan", error)
            window._activation_busy = False
            if not window.closing:
                window.signals.maintenance.emit("Installed update check failed. Try again in Settings.")
            return
        if not window.closing:
            window.signals.activation_checked.emit(status)

    thread = Thread(target=checked, daemon=True)
    window._maintenance_threads.append(thread)
    thread.start()


def apply_activation_status(window: MainWindow, status: ActivationStatus) -> None:
    window._activation_busy = False
    if window.closing:
        return
    previous = window._activation_status
    if not status.restart_available or previous is None or previous.installed != status.installed:
        window._restart_generation += 1
        window._restart_command = None
        window._restart_preparing = False
    window._activation_status = status
    window.running_version.setText("Running version: " + status.running.label)
    window.installed_version.setText(
        "Installed version: " + status.installed.label if status.installed else status.message
    )
    window.update_banner.setVisible(status.restart_available)
    window.update_message.setText("Update installed — restart to finish")
    window.refresh_restart_state()


def request_update_restart(window: MainWindow) -> None:
    if not window._activation_status or not window._activation_status.restart_available:
        window.check_installed_update()
        return
    if window._restart_requested:
        window._restart_requested = False
        window._restart_generation += 1
        window._restart_preparing = False
        window._restart_command = None
        window.update_message.setText("Update installed — restart to finish")
    else:
        window._restart_requested = True
    window.refresh_restart_state()


def refresh_restart_state(window: MainWindow) -> None:
    if window.closing or not window._activation_status or not window._activation_status.restart_available:
        return
    busy = (
        bool(window.worker and window.worker.isRunning())
        or window.mobile.is_busy()
        or window._phone_rebinding
    )
    if window._restart_requested and busy:
        if window._restart_command is not None or window._restart_preparing:
            window._restart_generation += 1
            window._restart_command = None
            window._restart_preparing = False
        window.update_message.setText("Update installed — restart after the current task")
        window.restart_button.setText("Cancel restart")
        QTimer.singleShot(500, window.refresh_restart_state)
        return
    window.restart_button.setText("Restart after task" if busy else "Restart now")
    if not window._restart_requested or window._restart_preparing:
        return
    if (
        not window.save_current_draft()
        or not window.assistants.flush()
        or not window.save_sites_drafts()
        or not window.retry_unsaved_response()
    ):
        window.update_message.setText("Restart waiting — save your work first. Check free disk space.")
        QTimer.singleShot(1500, window.refresh_restart_state)
        return
    if window._restart_command:
        window.force_quit = True
        window.close()
        return
    _start_restart_preparation(window, window._activation_status)


def _start_restart_preparation(window: MainWindow, status: ActivationStatus) -> None:
    window._restart_preparing = True
    window.update_message.setText("Verifying the installed update before restart…")
    generation = window._restart_generation

    def prepared() -> None:
        try:
            command = window.activation_monitor.prepare_restart_command(status, os.getpid())
            error = ""
        except (OSError, ValueError) as exc:
            command, error = None, str(exc)
        except Exception as failure:
            log_unexpected("ui.update.prepare", failure)
            command = None
            error = "The update could not be prepared. Try again in Settings."
            if not window.closing:
                window.signals.maintenance.emit(error)
        if not window.closing:
            window.signals.restart_prepared.emit((command, generation, status.installed), error)

    thread = Thread(target=prepared, daemon=True)
    window._maintenance_threads.append(thread)
    thread.start()


def restart_prepared(
    window: MainWindow, receipt: tuple[list[str] | None, int, ReleaseIdentity | None], error: str
) -> None:
    command, generation, installed = receipt
    if (
        generation != window._restart_generation
        or window._activation_status is None
        or installed != window._activation_status.installed
    ):
        return
    window._restart_preparing = False
    if window.closing or not window._restart_requested:
        return
    if error or not command:
        window._restart_requested = False
        window.update_message.setText("Restart could not be prepared. " + error)
        window.restart_button.setText("Retry restart")
        return
    window._restart_command = command
    window.refresh_restart_state()


ACTIONS = (
    check_installed_update,
    apply_activation_status,
    request_update_restart,
    refresh_restart_state,
    restart_prepared,
)
