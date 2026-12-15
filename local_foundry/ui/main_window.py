"""The desktop shell composes views, controllers and small Qt adapters."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow

from local_foundry.config import Config
from local_foundry.controllers.conversations import ConversationController, draft_key
from local_foundry.controllers.memory import MemoryController
from local_foundry.controllers.recipes import RecipeController
from local_foundry.controllers.settings import SettingsController
from local_foundry.controllers.work import WorkController
from local_foundry.events import State
from local_foundry.ui.actions import register_actions
from local_foundry.ui.bindings import ActionDispatcher, CompatBindings
from local_foundry.ui.bootstrap import connect_signals, initialize_window
from local_foundry.ui.read_aloud import ReadAloud
from local_foundry.ui.services import ServiceCallbacks, create_services
from local_foundry.ui.state import WindowState
from local_foundry.ui.workers import Signals


class MainWindow(QMainWindow):
    def __init__(
        self,
        config: Config,
        *,
        background: bool,
        plugin_factory: Callable,
        sampler: Callable[[], dict],
        day: Callable[[], str],
        monotonic: Callable[[], float],
        address: Callable[[str], str | None],
    ) -> None:
        super().__init__()
        self._state = WindowState(background_enabled=background)
        self.task_state = State.IDLE
        self._bindings = CompatBindings(self)
        self._sampler = sampler
        self._day = day
        self._monotonic = monotonic
        self._preferred_address = address
        register_actions(self._bindings)
        self.dispatcher = ActionDispatcher(self)
        self.signals = Signals()
        connect_signals(self)
        callbacks = ServiceCallbacks(
            self.signals.network.emit,
            self.signals.recipe.emit,
            self.signals.mobile.emit,
            lambda: bool(self.worker and self.worker.isRunning()),
            self.runtime_snapshot,
        )
        self._services = create_services(config, callbacks, plugin_factory)
        self.conversations = ConversationController(self.store)
        self.work_results = WorkController(self.config.project_root, self.policy, self.store)
        self.settings_controller = SettingsController(self.config, self.store)
        self.memory_controller = MemoryController(self.store, self.approvals)
        self.recipes_controller = RecipeController(self.store, self.recipes)
        self.reader = ReadAloud(self)
        initialize_window(self)

    def __getattr__(self, name: str) -> Any:
        fields = self.__dict__
        state = fields.get("_state")
        if state is not None and name in state.__dataclass_fields__:
            return getattr(state, name)
        services = fields.get("_services")
        if services is not None and name in services.__dataclass_fields__:
            return getattr(services, name)
        bindings = fields.get("_bindings")
        if bindings is not None:
            return bindings.read(name)
        raise AttributeError(name)

    def __setattr__(self, name: str, value: Any) -> None:
        fields = self.__dict__
        state = fields.get("_state")
        services = fields.get("_services")
        if state is not None and name in state.__dataclass_fields__:
            setattr(state, name, value)
        elif services is not None and name in services.__dataclass_fields__:
            setattr(services, name, value)
        elif fields.get("_bindings") is None or not fields["_bindings"].write(name, value):
            super().__setattr__(name, value)

    def runtime_snapshot(self) -> dict:
        ready = self._health_ready and self.config.model in self._model_names
        return {
            "runtime_ready": self._health_ready,
            "model_available": self.config.model in self._model_names,
            "status_message": "Local AI ready"
            if ready
            else "Laptop connected; local AI needs attention. Open Settings on the laptop.",
        }

    @staticmethod
    def draft_key(conversation: int | None) -> str:
        return draft_key(conversation)

    def closeEvent(self, event: QCloseEvent) -> None:
        # An unexpected shutdown fault must leave the window available for recovery.
        event.ignore()
        self.voice_call.hide()
        self.dispatcher.callback(self._bindings.invoke, "closeEvent", event)

    # These entry methods remain explicit for existing integrations/test hooks.
    def refresh_models(self) -> None:
        self._bindings.invoke("refresh_models")

    def poll_telemetry(self) -> None:
        self._bindings.invoke("poll_telemetry")

    def check_health(self) -> None:
        self._bindings.invoke("check_health")

    def automatic_backup(self) -> None:
        self._bindings.invoke("automatic_backup")

    def install_tray(self) -> None:
        self._bindings.invoke("install_tray")

    def restore_phone_access(self) -> None:
        self._bindings.invoke("restore_phone_access")
