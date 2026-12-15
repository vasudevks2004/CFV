"""Reserve the desktop worker slot without entering the normal chat persistence or tool paths."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal, Slot

from local_foundry.cancellation_worker import start as start_cancellation
from local_foundry.ui.workers import JobWorker
from local_foundry.voice_call import MODEL_FAILED, CallTurn

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


class TurnRunner(QObject):
    heard = Signal(str)
    answer = Signal(str)
    problem = Signal(str)
    released = Signal()

    def __init__(self, owner: MainWindow) -> None:
        super().__init__(owner)
        self.owner = owner
        self.worker: JobWorker | None = None
        self.stopping = False
        self.thinking = False

    def start(self, pcm: bytes, history: list[dict]) -> None:
        if self.worker is not None or self.owner.is_busy():
            raise RuntimeError("Busy")
        with self.owner.mobile.desktop_guard():
            config = self.owner.config
            turn = CallTurn(self.owner.api, config.model, config.context, history.copy(), pcm)
            worker = JobWorker(turn)
            worker.task_event.connect(self._event)
            worker.done.connect(self._done)
            worker.failure.connect(self._failed)
            worker.finished.connect(self._finished)
            self.thinking = False
            self.worker = worker
            self.owner.worker = worker
            worker.start()

    def cancel(self) -> None:
        if self.worker is not None and not self.stopping:
            self.stopping = True
            cancel = self.worker.task.cancel
            cancel.event.set()
            start_cancellation(cancel, self.owner.signals.maintenance.emit, name="naadan-call-stop")

    @Slot(dict)
    def _event(self, event: dict) -> None:
        if self.sender() is self.worker and not self.stopping and event["kind"] == "heard":
            self.thinking = True
            self.heard.emit(event["text"])

    @Slot(object)
    def _done(self, text: str) -> None:
        if self.sender() is self.worker and not self.stopping:
            self.answer.emit(text)

    @Slot(str)
    def _failed(self, detail: str) -> None:
        if self.sender() is self.worker and not self.stopping:
            # Discard exception text, which may contain a request or native diagnostics.
            self.problem.emit(
                MODEL_FAILED if self.thinking else "Couldn't recognize that. Try a shorter, clearer phrase."
            )

    @Slot()
    def _finished(self) -> None:
        worker = self.worker
        if worker is None or self.sender() is not worker:
            return
        if self.owner.worker is worker:
            self.owner.worker = None
        self.worker = None
        self.stopping = False
        worker.deleteLater()
        self.released.emit()

    def shutdown(self) -> None:
        self.cancel()
        if self.worker is not None:
            self.worker.wait()
