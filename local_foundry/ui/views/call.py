"""Native, keyboard-accessible control surface for an ephemeral voice session."""

from enum import StrEnum

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.widgets import label


class Phase(StrEnum):
    OFF = "Call Naadan"
    READY = "Ready"
    LISTENING = "Listening"
    DECODING = "Recognizing speech"
    THINKING = "Thinking"
    SPEAKING = "Speaking"
    MUTED = "Muted"


_HINTS = {
    Phase.OFF: "Start a private voice chat with your local model. Your microphone is off.",
    Phase.READY: "Choose Talk, then Done speaking. Or hold V while you speak.",
    Phase.LISTENING: "Microphone on. Choose Done speaking or release V to send.",
    Phase.DECODING: "Microphone off. Transcribing on this PC.",
    Phase.THINKING: "Microphone off. Preparing a local reply.",
    Phase.SPEAKING: "Microphone off. Interrupt to stop playback and take your turn.",
    Phase.MUTED: "Microphone and playback off. Unmute, then choose Talk to continue.",
}


class VoiceMark(QLabel):
    """A static waveform icon, not a simulated audio meter."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("assistAccent")
        self.setFixedSize(66, 50)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self.palette().color(QPalette.ColorRole.WindowText), 4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for index, height in enumerate((3, 9, 16, 6, 20, 12, 7, 3)):
            x = 5 + 8 * index
            painter.drawLine(x, 25 - height, x, 25 + height)
        painter.end()


class CallView(QDialog):
    def __init__(self, owner: QWidget) -> None:
        super().__init__(owner)
        self.setWindowTitle("Call Naadan")
        self.resize(510, 535)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 20, 26, 24)
        layout.setSpacing(12)
        heading = QHBoxLayout()
        heading.addWidget(label("naadan.ai   /   Call", "assistAccent"), 1)
        heading.addWidget(label("English (US)  ·  Offline", "assistHint"))
        layout.addLayout(heading)
        layout.addWidget(VoiceMark(), 0, Qt.AlignmentFlag.AlignCenter)
        self.status = label("", "assistTitle")
        self.hint = label("", "assistHint")
        self.notice = label("", "assistError")
        for item in (self.status, self.hint, self.notice):
            item.setAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(item)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setUndoRedoEnabled(False)
        self.transcript.setAccessibleName("Temporary call transcript")
        self.transcript.setPlaceholderText(
            "What you say and Naadan’s replies appear here.\n\n"
            "No tools or saved chats. Ending the call clears this transcript."
        )
        self.transcript.setMinimumHeight(112)
        layout.addWidget(self.transcript, 1)
        self.automatic = QCheckBox("Hands-free  ·  Listen on Start and after each reply")
        self.automatic.setToolTip("Pause after speaking to send. Switching away mutes the call.")
        self.automatic.setMinimumHeight(32)
        layout.addWidget(self.automatic)
        self.mode_label = label("", "assistHint")
        self.mode_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mode_label.setMinimumHeight(32)
        layout.addWidget(self.mode_label)
        self._controls(layout)
        self.display(Phase.OFF)

    def _controls(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        self.mute = QPushButton("Mute")
        # Reserve space for Unmute so the hit target stays put when toggled.
        self.mute.setMinimumWidth(100)
        self.action = QPushButton()
        self.end = QPushButton()
        for control, style in ((self.mute, "secondaryCompact"), (self.action, "primary"), (self.end, "stop")):
            control.setAutoDefault(False)
            control.setMinimumHeight(42)
            control.setObjectName(style)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(control, int(control is self.action))
        layout.addLayout(row)

    def display(self, phase: Phase, message: str = "", *, stopping: bool = False) -> None:
        self.phase = phase
        off = phase == Phase.OFF
        self.status.setText(phase.value)
        self.status.setAccessibleName(f"Call status, {phase.value}")
        hands_free = self.automatic.isChecked()
        hint = _HINTS[phase]
        if hands_free and phase == Phase.LISTENING:
            hint = "Microphone on. Pause briefly or choose Done speaking to send."
        self.hint.setText(hint if not stopping else "Finishing the previous turn…")
        self.notice.setText(message)
        self.notice.setVisible(bool(message))
        self.automatic.setVisible(off)
        self.mode_label.setVisible(not off)
        mode = "Hands-free" if hands_free else "Push to talk"
        self.mode_label.setText(f"{mode}  ·  20 seconds per turn  ·  Local only")
        self.mute.setVisible(not off)
        self.mute.setText("Unmute" if phase == Phase.MUTED else "Mute")
        self.end.setText("Close" if off else "End call")
        action = {
            Phase.OFF: "Start call",
            Phase.READY: "Talk",
            Phase.LISTENING: "Done speaking",
            Phase.MUTED: "Talk",
        }.get(phase, "Interrupt")
        self.action.setText(action)
        self.action.setEnabled(not stopping and phase != Phase.MUTED)
        self.action.setAccessibleName(action)
