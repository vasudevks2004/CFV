"""Half-duplex, foreground-only calls with explicit capture and playback lifetimes."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QHideEvent, QKeyEvent

from local_foundry.call_speech import MAX_SECONDS, check_recognizer
from local_foundry.offline_speech import DesktopVoice, SpeechUnavailable
from local_foundry.ui.call_audio import Microphone
from local_foundry.ui.call_turn import TurnRunner
from local_foundry.ui.views.call import CallView, Phase
from local_foundry.voice_call import Utterance

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

_BUSY = "Another task is running. Wait for it to finish and try again."
_AUDIO = "Check the default audio devices in Windows, then try again."
_PAUSED = "Call muted because you switched away."
_HISTORY_LIMIT = 24


class CallDialog(CallView):
    def __init__(self, owner: MainWindow) -> None:
        super().__init__(owner)
        self.owner = owner
        self.history: list[dict] = []
        self.question = ""
        self.microphone = Microphone()
        self.voice: DesktopVoice | None = None
        self.audio = Utterance()
        self.started = 0.0
        self.held = False
        self.runner = TurnRunner(owner)
        self.runner.heard.connect(self._heard)
        self.runner.answer.connect(self._answer)
        self.runner.problem.connect(self._problem)
        self.runner.released.connect(self._released)
        self.tick = QTimer(self)
        self.tick.setInterval(40)
        self.tick.timeout.connect(self._poll)
        self.resume = QTimer(self)
        self.resume.setSingleShot(True)
        self.resume.timeout.connect(self._listen)
        self.action.clicked.connect(self._act)
        self.mute.clicked.connect(self._toggle_mute)
        self.end.clicked.connect(self.reject)
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.aboutToQuit.connect(self.shutdown)

    def _foreground(self) -> bool:
        return (
            self.isVisible()
            and not self.isMinimized()
            and self.isActiveWindow()
            and QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive
        )

    def _act(self) -> None:
        if self.phase == Phase.OFF:
            self._start()
        elif self.phase == Phase.READY:
            self._listen()
        elif self.phase == Phase.LISTENING:
            self._submit()
        elif self.phase != Phase.MUTED:
            self._reset(Phase.READY, "Interrupted. Choose Talk when you’re ready.")

    def _start(self) -> None:
        if self.owner.is_busy() or self.runner.worker is not None:
            self.display(Phase.OFF, _BUSY)
            return
        try:
            check_recognizer()
            self.microphone.check()
            DesktopVoice().check_english()
        except SpeechUnavailable as error:
            self.display(Phase.OFF, str(error))
            return
        except (OSError, RuntimeError):
            self.display(Phase.OFF, _AUDIO)
            return
        self.owner.reader.stop()
        self.display(Phase.READY)
        self.action.setFocus()
        if self.automatic.isChecked():
            self._listen()

    def _listen(self) -> None:
        self.resume.stop()
        if self.phase != Phase.READY or self.runner.worker is not None:
            return
        if not self._foreground():
            self._reset(Phase.MUTED, _PAUSED)
            return
        if self.owner.is_busy():
            self._problem(_BUSY)
            return
        try:
            self.started = time.monotonic()
            self.microphone.start()
            self.display(Phase.LISTENING)
            if self.held:
                self.hint.setText("Microphone on. Release V to send.")
            self.tick.start()
        except SpeechUnavailable as error:
            self._problem(str(error))
        except (OSError, RuntimeError):
            self._problem(_AUDIO)

    def _poll(self) -> None:
        if not self._foreground():
            self._pause()
            return
        try:
            if self.phase == Phase.LISTENING:
                automatic = self.automatic.isChecked() and not self.held
                elapsed = time.monotonic() - self.started
                if self.audio.feed(self.microphone.read(), automatic=automatic) or elapsed >= MAX_SECONDS:
                    self._submit()
            elif self.phase == Phase.SPEAKING and self.voice is not None and self.voice.done():
                self.tick.stop()
                self.voice = None
                self.display(Phase.READY)
                if self.automatic.isChecked():
                    self.hint.setText("Hands-free will listen again in a moment.")
                    self.resume.start(450)
        except SpeechUnavailable as error:
            self._problem(str(error))
        except (OSError, RuntimeError):
            self._problem(_AUDIO)

    def _submit(self) -> None:
        self.tick.stop()
        self.held = False
        self.microphone.close()
        if not self._foreground():
            self._pause()
            return
        try:
            pcm = self.audio.take()
            self.audio = Utterance()
            self.display(Phase.DECODING)
            self.runner.start(pcm, self.history)
        except SpeechUnavailable as error:
            self._problem(str(error))
        except RuntimeError:
            self._problem(_BUSY)

    def _heard(self, text: str) -> None:
        if self.phase == Phase.DECODING:
            self.question = text
            self._render()
            self.display(Phase.THINKING)

    def _answer(self, text: str) -> None:
        if self.phase != Phase.THINKING:
            return
        if not self._foreground():
            self._pause()
            return
        self.history.extend(
            [{"role": "user", "content": self.question}, {"role": "assistant", "content": text}]
        )
        self.history = self.history[-_HISTORY_LIMIT:]
        self.question = ""
        self._render()
        try:
            self.voice = DesktopVoice()
            self.voice.speak(text)
            self.display(Phase.SPEAKING)
            self.tick.start()
        except SpeechUnavailable as error:
            self._problem(str(error))

    def _render(self) -> None:
        lines = [
            ("You" if row["role"] == "user" else "Naadan") + "\n" + row["content"] for row in self.history
        ]
        if self.question:
            lines.append("You\n" + self.question)
        self.transcript.setPlainText("\n\n".join(lines))
        bar = self.transcript.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _toggle_mute(self) -> None:
        if self.phase == Phase.MUTED:
            self.display(Phase.READY, stopping=self.runner.stopping)
        else:
            self._reset(Phase.MUTED)

    def _problem(self, message: str) -> None:
        self._reset(Phase.READY, message)

    def _reset(self, target: Phase, message: str = "") -> None:
        self.tick.stop()
        self.resume.stop()
        self.held = False
        self.microphone.close()
        self.audio = Utterance()
        self.runner.cancel()
        voice, self.voice = self.voice, None
        if voice is not None:
            try:
                voice.stop()
            except SpeechUnavailable:
                message = "Windows could not confirm that playback stopped."
                self.owner.statusBar().showMessage(message, 10000)
        self.question = ""
        if target == Phase.OFF:
            self.history.clear()
            self.automatic.setChecked(False)
        self._render()
        self.display(target, message, stopping=self.runner.stopping)

    def _released(self) -> None:
        self.display(self.phase, self.notice.text())

    def _pause(self) -> None:
        if self.phase not in (Phase.OFF, Phase.MUTED):
            self._reset(Phase.MUTED, _PAUSED)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowDeactivate or (
            event.type() == QEvent.Type.WindowStateChange and self.isMinimized()
        ):
            self._pause()
        return super().event(event)

    def hideEvent(self, event: QHideEvent) -> None:
        self._reset(Phase.OFF)
        super().hideEvent(event)

    def shutdown(self) -> None:
        self.hide()
        self.runner.shutdown()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() != Qt.Key.Key_V or event.modifiers() != Qt.KeyboardModifier.NoModifier:
            super().keyPressEvent(event)
            return
        if not event.isAutoRepeat() and self.phase == Phase.READY and self.runner.worker is None:
            self.held = True
            self._listen()
        event.accept()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_V and self.held:
            if not event.isAutoRepeat() and self.phase == Phase.LISTENING:
                self._submit()
            event.accept()
        else:
            super().keyReleaseEvent(event)
