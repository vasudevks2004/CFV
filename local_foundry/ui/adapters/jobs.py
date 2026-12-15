"""Jobs widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)

from local_foundry.branding import APP_NAME
from local_foundry.cancellation_worker import start as start_cancellation

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


from local_foundry.ui.signal_relay import JobRelay
from local_foundry.ui.widgets import button, label
from local_foundry.ui.workers import JobWorker


def notify(window: MainWindow, text: str) -> None:
    QMessageBox.information(window, APP_NAME, text[:12000])


def is_busy(window: MainWindow) -> bool:
    if (window.worker and window.worker.isRunning()) or window.mobile.is_busy():
        window.statusBar().showMessage("A task is running. Use Stop before starting another.", 5000)
        return True
    return False


def start_job(
    window: MainWindow,
    operation: Callable,
    callback: Callable | None = None,
    *,
    relay: JobRelay | None = None,
) -> bool:
    if window.is_busy():
        return False
    try:
        with window.mobile.desktop_guard():
            window.worker = JobWorker(operation)
            if (
                relay is None
                and window.active_message
                and window.conversation_id
                and window.live_response_id is None
            ):
                window.live_response_id = window.store.begin_response(window.conversation_id)
            window._job_relay = relay or JobRelay(window, callback)
            window.worker.task_event.connect(window._job_relay.task_event)
            window.worker.ask.connect(window._job_relay.ask)
            window.worker.done.connect(window._job_relay.done)
            window.worker.failure.connect(window._job_relay.failed)
            window.worker.finished.connect(window._job_relay.finished)
            window.stop.setEnabled(True)
            window.stop.show()
            window.send_button.setEnabled(False)
            window.model.setEnabled(False)
            window.plugins_page.set_busy(True)
            window.sites_page.set_busy(True)
            window._job_serial += 1
            window.worker.start()
    except RuntimeError as exc:
        window.statusBar().showMessage(str(exc), 5000)
        return False
    return True


def confirm_tool(window: MainWindow, action: str, payload: dict) -> None:
    if not window.worker:
        return
    dialog = QDialog(window)
    dialog.setWindowTitle("Confirm requested change")
    dialog.resize(780, 600)
    layout = QVBoxLayout(dialog)
    layout.addWidget(label(action, "title"))
    body = QPlainTextEdit(json.dumps(payload, indent=2))
    body.setReadOnly(True)
    layout.addWidget(body)
    controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    controls.button(QDialogButtonBox.StandardButton.Ok).setText("Approve this exact change")
    controls.accepted.connect(dialog.accept)
    controls.rejected.connect(dialog.reject)
    layout.addWidget(controls)

    def stop_waiting() -> None:
        window.stop_task()
        dialog.reject()

    layout.addWidget(button("Stop task", stop_waiting, "stop"))
    if dialog.exec() == QDialog.DialogCode.Accepted:
        window.worker.approval_token = window.approvals.issue(action, payload)
    window.worker.approval_ready.set()


def stop_task(window: MainWindow) -> None:
    window.recipe_steps.clear()
    window.recipe_mode = False
    window.mobile.cancel_active()
    if window.worker and window.worker.isRunning():
        start_cancellation(
            window.worker.task.cancel,
            window.signals.maintenance.emit,
            name="naadan-desktop-stop",
        )
        window.statusBar().showMessage("Stopping request and all task subprocesses…")


ACTIONS = (
    notify,
    is_busy,
    start_job,
    confirm_tool,
    stop_task,
)
