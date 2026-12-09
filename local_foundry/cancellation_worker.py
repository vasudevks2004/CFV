"""Entry boundary for asynchronous cancellation of an existing local task."""

from collections.abc import Callable
from threading import Thread

from local_foundry.diagnostics import log_unexpected, safe_ui_failure
from local_foundry.events import Cancellation


def run(cancel: Cancellation, notify: Callable[[str], None]) -> None:
    try:
        cancel.stop()
    except Exception as error:
        log_unexpected("cancellation.worker", error)
        notify(safe_ui_failure())


def start(cancel: Cancellation, notify: Callable[[str], None], *, name: str) -> Thread:
    worker = Thread(target=run, args=(cancel, notify), name=name, daemon=True)
    worker.start()
    return worker
