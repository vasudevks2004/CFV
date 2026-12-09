"""Compatibility aliases and the single user-intent entry boundary.

The legacy Window API remains available while views own their widgets and
controllers own their application decisions. Aliases contain no business rules.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Any

from local_foundry.diagnostics import log_unexpected, safe_ui_failure

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


class CompatBindings:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.fields: dict[str, tuple[object, str]] = {}
        self.actions: dict[str, Callable] = {}

    def publish(self, view: Any) -> None:
        for name in view.EXPORTED_FIELDS:
            if name in self.fields:
                raise ValueError(f"Duplicate view binding: {name}")
            self.fields[name] = (view, name)

    def read(self, name: str) -> Any:
        if name in self.fields:
            owner, attribute = self.fields[name]
            return getattr(owner, attribute)
        if name in self.actions:
            return self.actions[name]
        raise AttributeError(name)

    def write(self, name: str, value: object) -> bool:
        if name not in self.fields:
            return False
        owner, attribute = self.fields[name]
        setattr(owner, attribute, value)
        return True

    def register(self, functions: tuple[Callable, ...]) -> None:
        for function in functions:
            if function.__name__ in self.actions:
                raise ValueError("Duplicate desktop action")
            # Only concrete receiver slots participate in Qt's meta-object system.
            self.actions[function.__name__] = partial(function, self.window)

    def invoke(self, name: str, *arguments: object) -> Any:
        return self.actions[name](*arguments)


class ActionDispatcher:
    def __init__(self, window: MainWindow) -> None:
        self.window = window

    def dispatch(self, name: str, *arguments: object) -> None:
        try:
            getattr(self.window, name)(*arguments)
        except Exception as error:
            log_unexpected("ui.intent.dispatch", error)
            self.window.statusBar().showMessage(safe_ui_failure(), 10000)

    def slot(self, name: str) -> Callable:
        return lambda *arguments: self.dispatch(name, *arguments)

    def callback(self, function: Callable, *arguments: object) -> None:
        try:
            function(*arguments)
        except Exception as error:
            log_unexpected("ui.callback.dispatch", error)
            self.window.statusBar().showMessage(safe_ui_failure(), 10000)
