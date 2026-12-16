"""Settings widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QFileDialog,
)

from local_foundry import preview
from local_foundry.desktop_lifecycle import set_login_start

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def select_model(window: MainWindow, value: str) -> None:
    try:
        with window.mobile.desktop_guard():
            window.settings_controller.select_model(
                value, busy=bool(window.worker and window.worker.isRunning())
            )
        if hasattr(window, "home_cards"):
            window.home_cards.restore_speed(window.store, window.config.model)
        if window.background_enabled:
            window.check_feature_readiness(force=True)
    except (RuntimeError, sqlite3.Error, OSError):
        window.model.blockSignals(True)
        window.model.setCurrentText(window.config.model)
        window.model.blockSignals(False)
        window.statusBar().showMessage("Finish or stop the active task before changing its model.", 5000)


def save_settings(window: MainWindow) -> None:
    if window.is_busy():
        return
    try:
        with window.mobile.desktop_guard():
            api = window.settings_controller.create_api(window.endpoint.text())
            window.settings_controller.replace_client(window.mobile, window.api, api)
            window.api = api
            window.health = window.settings_controller.create_health(api)
            window._health_busy = False
            window._health_ready = False
            window._model_names = []
            window.workflow.api = api
            window.settings_controller.save_runtime_settings(
                api.url, window.coder.currentText, window.context.value
            )
        window.model_status.setText("Settings saved. Refresh to check the local service.")
        if window.background_enabled:
            window.check_feature_readiness(force=True)
    except (ValueError, RuntimeError) as exc:
        window.notify(str(exc))


def change_login_start(window: MainWindow, value: bool) -> None:
    if preview.active():
        return
    try:
        window.settings_controller.save_login_start(value, set_login_start)
    except (OSError, RuntimeError) as error:
        window.login_toggle.blockSignals(True)
        window.login_toggle.setChecked(not value)
        window.login_toggle.blockSignals(False)
        window.statusBar().showMessage(str(error), 10000)


def choose_tools_runtime(window: MainWindow) -> None:
    if window.is_busy():
        return
    filename, _ = QFileDialog.getOpenFileName(
        window,
        "Python runtime for optional image and browser tools",
        window.store.setting("tool_python", ""),
        "Python executable (python.exe)",
    )
    if window.settings_controller.select_tools_runtime(filename):
        window.statusBar().showMessage(
            "Optional tools runtime saved. Chat and Work use the bundled app runtime.", 10000
        )
        window.check_feature_readiness(force=True)


ACTIONS = (
    select_model,
    save_settings,
    change_login_start,
    choose_tools_runtime,
)
