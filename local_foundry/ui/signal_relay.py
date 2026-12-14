"""Concrete QObject receivers keep cross-thread delivery on the GUI thread."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Slot

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


class SignalRelay(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window

    @Slot(str)
    def network(self, text: str) -> None:
        self.window.dispatcher.dispatch("network_status", text)

    @Slot(int)
    def recipe(self, identifier: int) -> None:
        self.window.dispatcher.dispatch("recipe_due", identifier)

    @Slot(dict)
    def telemetry(self, values: dict) -> None:
        self.window.dispatcher.dispatch("display_telemetry", values)

    @Slot(list, str)
    def models(self, names: list, status: str) -> None:
        self.window.dispatcher.dispatch("show_models", names, status)

    @Slot()
    def mobile(self) -> None:
        self.window.dispatcher.dispatch("refresh_phone")

    @Slot(bool, str)
    def health(self, ready: bool, text: str) -> None:
        self.window.dispatcher.dispatch("show_health", ready, text)

    @Slot(object, bool, str)
    def health_checked(self, health: object, ready: bool, text: str) -> None:
        self.window.dispatcher.dispatch("apply_health_result", health, ready, text)

    @Slot(object, list, str)
    def models_checked(self, api: object, names: list, text: str) -> None:
        self.window.dispatcher.dispatch("apply_models_result", api, names, text)

    @Slot(str)
    def maintenance(self, text: str) -> None:
        self.window.dispatcher.callback(self.window.statusBar().showMessage, text, 10000)

    @Slot(str)
    def phone_rebound(self, error: str) -> None:
        self.window.dispatcher.dispatch("phone_rebound", error)

    @Slot(object, dict)
    def readiness_checked(self, identity: object, result: dict) -> None:
        self.window.dispatcher.dispatch("apply_feature_readiness", identity, result)

    @Slot(object)
    def activation_checked(self, status: object) -> None:
        self.window.dispatcher.dispatch("apply_activation_status", status)

    @Slot(object, str)
    def restart_prepared(self, receipt: object, error: str) -> None:
        self.window.dispatcher.dispatch("restart_prepared", receipt, error)


class JobRelay(QObject):
    def __init__(self, window: MainWindow, callback: Callable | None) -> None:
        super().__init__(window)
        self.window, self.callback = window, callback

    @Slot(dict)
    def task_event(self, value: dict) -> None:
        self.window.dispatcher.dispatch("on_event", value)

    @Slot(str, dict)
    def ask(self, action: str, payload: dict) -> None:
        self.window.dispatcher.dispatch("confirm_tool", action, payload)

    @Slot(object)
    def done(self, result: object) -> None:
        self.window.dispatcher.callback(self.callback or self.window.show_result, result)

    @Slot(str)
    def failed(self, error: str) -> None:
        self.window.dispatcher.dispatch("job_failed", error)

    @Slot()
    def finished(self) -> None:
        try:
            self.window.dispatcher.dispatch("job_finished")
        finally:
            self.callback = None
            self.deleteLater()
