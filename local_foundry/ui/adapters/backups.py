"""Backups widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import time
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from local_foundry.automation import Recipes
from local_foundry.diagnostics import log_unexpected
from local_foundry.events import State, Task
from local_foundry.ollama import Ollama
from local_foundry.runtime_health import RuntimeHealth

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

AUTO_BACKUP_RETRY_SECONDS = 300
RESTORED_MODEL_NAME_LIMIT = 201
MIN_CONTEXT_SIZE = 1024
MAX_CONTEXT_SIZE = 32768


def automatic_backup(window: MainWindow) -> None:
    day = window._day()
    if (
        window.closing
        or window.store.setting("last_backup_day") == day
        or (
            window._last_backup_attempt is not None
            and window._monotonic() - window._last_backup_attempt < AUTO_BACKUP_RETRY_SECONDS
        )
    ):
        return
    window._last_backup_attempt = window._monotonic()

    def saved() -> None:
        try:
            window.store.auto_backup()
            window.store.set_setting("last_backup_day", day)
        except Exception as error:
            log_unexpected("ui.backup.automatic", error)
            window.signals.maintenance.emit(
                "Automatic backup needs attention. Open Settings to back up your chats."
            )

    thread = Thread(target=saved, daemon=True)
    window._maintenance_threads.append(thread)
    thread.start()


def backup_chats(window: MainWindow) -> None:
    if window.is_busy() or not window.assistants.flush():
        return
    window.save_current_draft()

    def operation(task: Task) -> str:
        task.transition(State.WORKING, "Backing up chats and settings")
        destination = (
            window.config.home
            / "backups"
            / (time.strftime("manual-%Y%m%d-%H%M%S-") + str(uuid4())[:8] + ".sqlite3")
        )
        return str(window.store.backup(destination))

    window.start_job(operation, lambda path: window.statusBar().showMessage("Backup saved: " + path, 15000))


def export_chats(window: MainWindow) -> None:
    if window.is_busy():
        return
    filename, kind = QFileDialog.getSaveFileName(
        window, "Export chats", str(window.config.home / "chats.json"), "JSON (*.json);;Markdown (*.md)"
    )
    if filename:
        window.start_job(
            lambda task: str(
                window.store.export_conversations(
                    Path(filename), "markdown" if "Markdown" in kind else "json"
                )
            ),
            lambda path: window.statusBar().showMessage("Export saved: " + path, 15000),
        )


def restore_chats(window: MainWindow) -> None:
    if window.is_busy() or not window.assistants.flush():
        return
    filename, _ = QFileDialog.getOpenFileName(
        window, "Restore chats", str(window.config.home / "backups"), "SQLite backups (*.sqlite3 *.db)"
    )
    if not filename or not _confirm_restore(window):
        return
    _restore_backup(window, filename)


def _confirm_restore(window: MainWindow) -> bool:
    return bool(
        QMessageBox.question(
            window,
            "Restore saved chats?",
            (
                "Replace chats, settings and Assistants data with this backup? This resets reminder "
                "history to that point. A safety backup will preserve your current data."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        == QMessageBox.StandardButton.Yes
    )


def _restore_backup(window: MainWindow, filename: str) -> None:
    window._draft_loading = True
    window._restore_in_progress = True
    window.assistants.page.setEnabled(False)

    def restored(task: Task) -> str:
        task.transition(State.WORKING, "Validating and restoring saved chats")
        window.recipes.close()
        window.mobile.stop()
        return str(window.store.restore(Path(filename)))

    def complete(path: str) -> None:
        window.conversation_id = None
        window.composer.clear()
        window.refresh_history()
        window.refresh_memory()
        window.reload_restored_settings()
        window.restart_recipes()
        window.refresh_recipes()
        window._draft_loading = False
        window._restore_in_progress = False
        window.assistants.reload()
        window.statusBar().showMessage("Chats restored. Previous data saved in " + path, 15000)
        QTimer.singleShot(100, window.restore_current_draft)
        QTimer.singleShot(150, window.restore_phone_access)

    if not window.start_job(restored, complete):
        window.assistants.page.setEnabled(True)
        window._draft_loading = False
        window._restore_in_progress = False


def restart_recipes(window: MainWindow) -> None:
    window.recipes.close()
    window.recipes = Recipes(window.store, window.signals.recipe.emit)
    window.recipes_controller.recipes = window.recipes
    window.recipes.start()


def reload_restored_settings(window: MainWindow) -> None:
    url = window.store.setting("ollama_url", window.config.ollama_url)
    try:
        api = Ollama(url)
    except (ValueError, TypeError):
        api = Ollama(window.config.ollama_url)
    window.mobile.replace_api(api)
    window.api.client.close()
    window.api = api
    window.workflow.api = api
    window.config.ollama_url = api.url
    window.health = RuntimeHealth(api.url, window.config.home)
    window._health_busy = False
    window._health_ready = False
    window._model_names = []
    for key in ("model", "coder"):
        value = window.store.setting(key, getattr(window.config, key))
        if isinstance(value, str) and 0 < len(value) < RESTORED_MODEL_NAME_LIMIT:
            setattr(window.config, key, value)
    context = window.store.setting("context", window.config.context)
    if type(context) is int and MIN_CONTEXT_SIZE <= context <= MAX_CONTEXT_SIZE:
        window.config.context = context
    window.endpoint.setText(api.url)
    window.coder.setCurrentText(window.config.coder)
    window.context.setValue(window.config.context)
    window.theme_select.setCurrentText(window.store.setting("theme", "dark"))
    window.apply_theme()
    window.refresh_models()


ACTIONS = (
    automatic_backup,
    backup_chats,
    export_chats,
    restore_chats,
    restart_recipes,
    reload_restored_settings,
)
