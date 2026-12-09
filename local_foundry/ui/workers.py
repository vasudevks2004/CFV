"""Qt worker and queued signals; failures cross one audited thread boundary."""

import sqlite3
from collections.abc import Callable
from threading import Event

import httpx
from PySide6.QtCore import QObject, QThread, Signal

from local_foundry.diagnostics import log_unexpected, safe_ui_failure
from local_foundry.events import Cancelled, State, Task


class JobWorker(QThread):
    task_event = Signal(dict)
    done = Signal(object)
    failure = Signal(str)
    ask = Signal(str, dict)

    def __init__(self, operation: Callable[[Task], object]) -> None:
        super().__init__()
        self.operation = operation
        self.task = Task(self.task_event.emit)
        self.approval_ready = Event()
        self.approval_token: str | None = None

    def approve(self, action: str, payload: dict) -> str | None:
        self.approval_ready.clear()
        self.approval_token = None
        self.ask.emit(action, payload)
        while not self.approval_ready.wait(0.1):
            self.task.cancel.check()
        return self.approval_token

    def run(self) -> None:
        try:
            self._execute()
        except Exception as error:
            log_unexpected("ui.worker.run", error)
            stopped = self.task.cancel.event.is_set()
            self._failure_state("Stopped by user" if stopped else safe_ui_failure(), stopped)
            self.failure.emit("Stopped by user" if stopped else safe_ui_failure())

    def _execute(self) -> None:
        try:
            result = self.operation(self.task)
            self.task.cancel.check()
            if self.task.state == State.WORKING:
                self.task.transition(State.FINISHED)
            self.done.emit(result)
        except Cancelled:
            self._publish_failure("Stopped by user", True)
        except (ValueError, RuntimeError, OSError, sqlite3.Error, httpx.HTTPError) as error:
            self._publish_failure(str(error), self.task.cancel.event.is_set())

    def _failure_state(self, message: str, stopped: bool) -> None:
        if self.task.state in {State.IDLE, State.WORKING, State.WAITING}:
            self.task.transition(State.STOPPED if stopped else State.FAILED, message)

    def _publish_failure(self, message: str, stopped: bool) -> None:
        message = "Stopped by user" if stopped else message
        self._failure_state(message, stopped)
        self.failure.emit(message)


class Signals(QObject):
    network = Signal(str)
    recipe = Signal(int)
    telemetry = Signal(dict)
    models = Signal(list, str)
    mobile = Signal()
    health = Signal(bool, str)
    health_checked = Signal(object, bool, str)
    models_checked = Signal(object, list, str)
    maintenance = Signal(str)
    phone_rebound = Signal(str)
    readiness_checked = Signal(object, dict)
    activation_checked = Signal(object)
    restart_prepared = Signal(object, str)
