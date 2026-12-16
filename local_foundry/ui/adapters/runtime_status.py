"""Runtime Status widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
from threading import Thread
from typing import TYPE_CHECKING, cast

from PySide6.QtWidgets import (
    QMessageBox,
)

from local_foundry.config import CANDIDATES
from local_foundry.diagnostics import log_unexpected
from local_foundry.events import State, Task

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def refresh_models(window: MainWindow) -> None:
    api = window.api

    def work() -> None:
        try:
            names = [item["name"] for item in api.get("/api/tags")["models"]]
            version = api.get("/api/version")["version"]
            if not window.closing:
                window.signals.models_checked.emit(
                    api, names, f"Ollama {version} · {len(names)} local models · loopback only"
                )
        except Exception as exc:
            log_unexpected("ui.models.refresh", exc)
            if not window.closing:
                window.signals.models_checked.emit(
                    api, [], "Ollama unavailable. Open Settings and choose Retry local AI."
                )
                window.signals.maintenance.emit(
                    "Ollama unavailable. Open Settings and choose Retry local AI."
                )

    Thread(target=work, daemon=True).start()


def show_models(window: MainWindow, names: list, status: str) -> None:
    window._model_names = names
    if names:
        window._health_ready = True
    window.model_status.setText(
        "Chat model ready · " + window.config.model
        if window.config.model in names
        else "Chat model unavailable · choose a downloaded model in Settings"
    )
    window.model_status.setToolTip(status)
    current = window.config.model
    window.model.blockSignals(True)
    window.model.clear()
    window.model.addItems(list(dict.fromkeys([*names, *CANDIDATES])))
    window.model.setCurrentText(current)
    window.model.blockSignals(False)
    if hasattr(window, "home_cards"):
        window.home_controls.show_models(names)
        summary = "\n".join(names[:3]) if names else "No installed models reported."
        window.home_cards.models[0].setText(summary)


def poll_telemetry(window: MainWindow) -> None:
    if window.telemetry_busy or window.closing:
        return
    window.telemetry_busy = True

    def work() -> None:
        try:
            values = window._sampler()
        except Exception as error:
            log_unexpected("ui.telemetry.sample", error)
            if not window.closing:
                window.signals.telemetry.emit({"unavailable": True})
                window.signals.maintenance.emit("Resource readings unavailable. Try again later.")
            return
        if not window.closing:
            window.signals.telemetry.emit(values)

    Thread(target=work, daemon=True).start()


def display_telemetry(window: MainWindow, values: dict) -> None:
    window.telemetry_busy = False
    if values.get("unavailable") is True:
        window.resources.setText("AI runs on your laptop")
        window.resources.setToolTip("Resource readings unavailable. Try again later.")
        if hasattr(window, "home_cards"):
            window.home_cards.update_resources({})
        return
    gpu = (
        f"GPU {values['vram_mb']:.0f} / {values['vram_total_mb']:.0f} MB"
        if values["vram_mb"] is not None
        else "GPU unavailable"
    )
    if hasattr(window, "home_cards"):
        window.home_cards.update_resources(values)
    window.resources.setText("AI runs on your laptop")
    window.resources.setToolTip(
        gpu
        + f"\nRAM {values['system_ram_mb'] / 1024:.1f} / {values['ram_total_mb'] / 1024:.1f} GB"
        + f"\nApp memory: {values['app_ram_mb']:.0f} MB"
    )


def network_status(window: MainWindow, text: str) -> None:
    window.network.setText(text)
    if hasattr(window, "home_controls"):
        window.home_controls.status.setText(text)


def network_get(window: MainWindow) -> None:
    if window.is_busy():
        return
    provider, url = window.provider.currentText(), window.network_url.text().strip()
    window.integrations.enabled[provider] = window.enable_network.isChecked()
    if not window.enable_network.isChecked():
        window.notify("Enable the selected integration first.")
        return
    if (
        QMessageBox.question(
            window,
            "Confirm one network request",
            f"GET {url}\n\nThis contacts {provider}. No chat or memory is sent.",
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    token = window.approvals.issue("network", {"provider": provider, "url": url})
    key, bearer = window.network_key.text(), window.network_bearer.text()

    def operation(task: Task) -> dict | list:
        task.transition(State.WORKING, "Performing explicitly approved network request")
        return cast(
            dict | list,
            window.integrations.request(provider, url, token, api_key=key, bearer=bearer, cancel=task.cancel),
        )

    window.start_job(
        operation, lambda result: window.network_output.setPlainText(json.dumps(result, indent=2))
    )


ACTIONS = (
    refresh_models,
    show_models,
    poll_telemetry,
    display_telemetry,
    network_status,
    network_get,
)
