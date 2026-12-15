"""One explicit speech session per desktop window, shared across both transcripts."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QMainWindow, QPushButton

from local_foundry.offline_speech import DesktopVoice, SpeechDevice, SpeechUnavailable


class ReadAloud(QObject):
    def __init__(self, window: QMainWindow, factory: Callable[[], SpeechDevice] = DesktopVoice) -> None:
        super().__init__(window)
        self._window = window
        self._factory = factory
        self._voice: SpeechDevice | None = None
        self.active: ReadButton | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._poll)

    def toggle(self, button: ReadButton) -> None:
        previous = self.active
        self.stop()
        if button is previous:
            return
        try:
            if self._voice is None:
                self._voice = self._factory()
            self._voice.speak(button.content())
        except SpeechUnavailable as error:
            self._unavailable(error)
            return
        self.active = button
        button.display(playing=True)
        self.timer.start()

    def _unavailable(self, error: SpeechUnavailable) -> None:
        self._voice = None
        self._window.statusBar().showMessage(str(error), 10000)

    def _reset(self) -> None:
        self.timer.stop()
        if self.active is not None:
            self.active.display(playing=False)
            self.active = None

    def stop(self) -> None:
        if self.active is not None and self._voice is not None:
            try:
                self._voice.stop()
            except SpeechUnavailable as error:
                self._unavailable(error)
        self._reset()

    def _poll(self) -> None:
        try:
            if self._voice is None or self._voice.done():
                self._reset()
        except SpeechUnavailable as error:
            self.stop()
            self._unavailable(error)


class ReadButton(QPushButton):
    def __init__(self, reader: ReadAloud, content: Callable[[], str]) -> None:
        super().__init__()
        self.reader = reader
        self.content = content
        self.setObjectName("messageCopy")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.display(playing=False)
        self.clicked.connect(lambda: self.reader.toggle(self))

    def display(self, *, playing: bool) -> None:
        self.setText("Stop" if playing else "Read aloud")
        self.setAccessibleName("Stop reading this reply" if playing else "Read this reply aloud")
        self.setToolTip("Stop reading" if playing else "Read aloud with an offline Windows voice")

    def hideEvent(self, event: QHideEvent) -> None:
        if self.reader.active is self:
            self.reader.stop()
        super().hideEvent(event)
