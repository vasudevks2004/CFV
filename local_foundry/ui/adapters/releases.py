"""Releases widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from local_foundry import preview
from local_foundry.config import ROOT
from local_foundry.desktop_lifecycle import login_start_enabled, set_login_start
from local_foundry.events import State, Task

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def install_update(window: MainWindow) -> None:
    if preview.active() or window.is_busy():
        return
    filename, _ = QFileDialog.getOpenFileName(
        window, "Install verified naadan.ai update", "", "Signed release (*.zip)"
    )
    if filename:
        window.apply_release(Path(filename))


def rollback_update(window: MainWindow) -> None:
    if preview.active() or window.is_busy():
        return
    if (
        QMessageBox.question(
            window,
            "Use the previous app version?",
            (
                "Keep your current data, save a safety backup, and switch to the "
                "previous verified app version?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        == QMessageBox.StandardButton.Yes
    ):
        window.apply_release(None)


def apply_release(window: MainWindow, package: Path | None) -> None:
    if preview.active():
        return
    window.save_current_draft()

    def operation(task: Task) -> str:
        from local_foundry.release_update import install_release, rollback_release

        task.transition(State.WORKING, "Verifying the app version and saving a safety backup")
        window.store.backup(
            window.config.home
            / "backups"
            / (time.strftime("before-update-%Y%m%d-%H%M%S-") + str(uuid4())[:8] + ".sqlite3")
        )
        return str(install_release(package) if package else rollback_release())

    def installed(path: str) -> None:
        from local_foundry.release_update import create_shortcuts

        executable = Path(path)
        create_shortcuts(executable, legacy_root=ROOT)
        if login_start_enabled():
            set_login_start(True, executable)
        window.statusBar().showMessage(
            "Update installed — restart to finish. Your saved work is retained.", 15000
        )
        window.check_installed_update()

    window.start_job(operation, installed)


ACTIONS = (
    install_update,
    rollback_update,
    apply_release,
)
