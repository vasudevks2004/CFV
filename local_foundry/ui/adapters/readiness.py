"""Readiness widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
from threading import Thread
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from local_foundry.branding import WINDOW_NAME
from local_foundry.config import Config
from local_foundry.diagnostics import log_unexpected
from local_foundry.events import Cancellation
from local_foundry.feature_readiness import check_readiness
from local_foundry.ollama import Ollama
from local_foundry.runtime_health import RuntimeHealth

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def check_health(window: MainWindow) -> None:
    if window.closing or window._health_busy:
        return
    window._health_busy = True
    health = window.health

    def checked() -> None:
        try:
            ready, text = health.check()
        except Exception as error:
            log_unexpected("ui.health.check", error)
            ready, text = False, "Local AI needs attention · check Settings"
            if not window.closing:
                window.signals.maintenance.emit("Local AI needs attention · check Settings")
        if not window.closing:
            window.signals.health_checked.emit(health, ready, text)

    Thread(target=checked, daemon=True).start()


def show_health(window: MainWindow, ready: bool, text: str) -> None:
    window._health_busy = False
    window._health_ready = ready
    window.model_status.setText(
        (
            "Chat model ready"
            if window.config.model in window._model_names
            else "Chat model unavailable · choose a downloaded model in Settings"
        )
        if ready
        else text
    )
    if ready:
        window.refresh_models()
    if window.tray:
        window.tray.setToolTip(WINDOW_NAME + " · " + text)


def apply_health_result(window: MainWindow, health: RuntimeHealth, ready: bool, text: str) -> None:
    if health is window.health and not window.closing:
        window.show_health(ready, text)


def apply_models_result(window: MainWindow, api: Ollama, names: list, status: str) -> None:
    if api is window.api and not window.closing:
        window.show_models(names, status)


def check_feature_readiness(window: MainWindow, *, force: bool = False) -> None:
    if window.closing or window._readiness_busy:
        return
    window._readiness_busy = True
    api = window.api
    identity = (api, window.config.model, window.config.coder)
    config = Config(
        home=window.config.home,
        project_root=window.config.project_root,
        ollama_url=window.config.ollama_url,
        model=window.config.model,
        coder=window.config.coder,
        context=window.config.context,
    )
    window._readiness_cancel = Cancellation()
    cancel = window._readiness_cancel

    def checked() -> None:
        try:
            result = check_readiness(config, api, cancel, force=force)
        except Exception as error:
            log_unexpected("ui.readiness.check", error)
            result = {
                name: {
                    "ready": False,
                    "message": "Readiness check interrupted. Try again.",
                    "action": "retry_connection",
                }
                for name in ("chat", "website_generation", "website_tools")
            }
            if not window.closing:
                window.signals.maintenance.emit("Readiness check interrupted. Try again.")
        if not window.closing:
            window.signals.readiness_checked.emit(identity, result)

    thread = Thread(target=checked, daemon=True)
    window._maintenance_threads.append(thread)
    thread.start()


def apply_feature_readiness(window: MainWindow, identity: tuple[Ollama, str, str], result: dict) -> None:
    window._readiness_busy = False
    if window.closing:
        return
    if identity != (window.api, window.config.model, window.config.coder):
        QTimer.singleShot(0, lambda: window.check_feature_readiness(force=True))
        return
    window._feature_readiness = result
    chat = result.get("chat", {})
    generation = result.get("website_generation", {})
    checking = result.get("website_tools", {})
    window.model_status.setText(chat.get("message", "Chat model readiness not checked"))
    window.sites_page.set_readiness(
        generation.get("ready"),
        checking.get("ready"),
        "\n".join(str(value.get("message", "")) for value in (generation, checking)),
    )
    window.sites_page.retry_connection_button.setText(
        "Choose models" if generation.get("action") == "settings" else "Retry connection"
    )
    window.readiness_diagnostics.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))


ACTIONS = (
    check_health,
    show_health,
    apply_health_result,
    apply_models_result,
    check_feature_readiness,
    apply_feature_readiness,
)
