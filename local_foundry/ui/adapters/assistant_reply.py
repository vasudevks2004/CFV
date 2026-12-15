"""Use the shared job/stop lifecycle, keeping assistant tokens out of Chat and logs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Slot

from local_foundry.assistant_context import stream_reply
from local_foundry.events import State, Task
from local_foundry.ui.signal_relay import JobRelay

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


class AssistantRelay(JobRelay):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, self._complete)
        self.context = window.assistants.context
        self.api = window.api
        self.config = window.config

    def generate(self, task: Task) -> None:
        task.transition(State.WORKING)
        for token in stream_reply(self.context, self.api, self.config, task.cancel):
            task.emit("assistant_text", token)

    @Slot(dict)
    def task_event(self, value: dict) -> None:
        if value["kind"] == "state":
            # Failure text may contain private details. Only forward the enum.
            self.window.dispatcher.dispatch("on_event", {**value, "text": value["state"]})
            return
        assistant = self.window.assistants
        assistant.partial += value["text"]
        if assistant.page.live:
            assistant.page.live.setText(assistant.partial)
            assistant.page.transcript.to_end()

    def _complete(self, result: object) -> None:
        self.window.assistants.finish()

    @Slot(str)
    def failed(self, error: str) -> None:
        problem = (
            "Reply stopped."
            if error == "Stopped by user"
            else ("Local AI couldn’t finish. Check the model in Settings and try again.")
        )
        self.window.dispatcher.callback(self.window.assistants.finish, problem)
