"""Work Results widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def remember_work_result(window: MainWindow, value: str) -> None:
    try:
        path, relative = window.work_results.validate(value)
        window._work_result_path = path
        window.work_card.set_result(relative)
        window.work_card.show()
        window.work_results.save_reference(window.conversation_id, relative)
    except (ValueError, OSError, sqlite3.Error):
        window.statusBar().showMessage(
            "The saved result location needs attention. Check the Files tab in Project workspace.", 8000
        )


def save_work_progress(window: MainWindow, state: str) -> None:
    if window.conversation_id is None or window._work_message_id is None:
        return
    try:
        window.work_results.save_progress(
            window.conversation_id,
            window._work_message_id,
            state,
            window.work_card._steps,
        )
    except (sqlite3.Error, OSError):
        window.statusBar().showMessage("Work progress could not be saved. Keep this window open.", 8000)


def open_work_result(window: MainWindow) -> None:
    if window._work_result_path is None:
        return
    try:
        path = window.work_results.open_path(window._work_result_path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    except (ValueError, OSError) as exc:
        window.statusBar().showMessage(str(exc), 8000)


ACTIONS = (
    remember_work_result,
    save_work_progress,
    open_work_result,
)
