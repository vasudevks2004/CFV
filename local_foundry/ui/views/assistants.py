"""The desktop-only Assistants page. It never parses model text as actions."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from local_foundry.chat_widgets import Composer
from local_foundry.theme import TOKENS, accent_colors, icon
from local_foundry.ui.views.assistant_feed import Feed, plain
from local_foundry.ui.views.assistant_naming import AssistantNaming
from local_foundry.ui.widgets import button, label

PANEL_BREAKPOINT = 850


class AssistantsPage(QFrame):
    submit_requested = Signal()
    memory_requested = Signal()
    reminder_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("assistCanvas")
        self._expanded: bool | None = None
        self.live: QLabel | None = None
        layout = QVBoxLayout(self)
        layout.setSpacing(18)
        self._toolbar(layout)
        self.naming = AssistantNaming()
        layout.addWidget(self.naming)
        self.notice = plain("", "assistError")
        self.notice.hide()
        layout.addWidget(self.notice)
        split = QHBoxLayout()
        split.setSpacing(20)
        self.chat = QWidget()
        column = QVBoxLayout(self.chat)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        self.stack = QStackedWidget()
        self.welcome = self._welcome()
        self.transcript = Feed("Assistant conversation", follow=True)
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.transcript)
        column.addWidget(self.stack, 1)
        self._composer(column)
        self.naming.dismissed.connect(self.composer.setFocus)
        split.addWidget(self.chat, 1)
        self.panel = self._activity()
        split.addWidget(self.panel)
        layout.addLayout(split, 1)

    def apply_theme(self, mode: str, accent: str | None) -> None:
        colors = accent_colors(mode, accent)
        sparkles = icon("sparkles", colors["accent_text"])
        self.mark.setPixmap(sparkles.pixmap(21, 21))
        self.memory.setIcon(icon("brain", TOKENS[mode]["text"]))
        self.example.setIcon(sparkles)
        self.repeat_example.setIcon(sparkles)
        self.send.setIcon(icon("send", colors["on_accent"]))

    def _toolbar(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)
        self.mark = QLabel()
        row.addWidget(self.mark)
        self.model = plain("", "assistHint")
        row.addWidget(self.model, 1)
        self.rename = button("Rename", self._rename)
        self.rename.setAccessibleName("Rename assistant")
        row.addWidget(self.rename)
        self.memory = button("Memory", self.memory_requested.emit)
        self.memory.setToolTip("Manage notes used only by Assistants")
        row.addWidget(self.memory)
        self.toggle = button("Activity", self._toggle, "assistToggle")
        self.toggle.setCheckable(True)
        self.toggle.setAccessibleName("Show or hide activity")
        row.addWidget(self.toggle)
        layout.addLayout(row)

    def set_name(self, name: str) -> None:
        self.transcript.assistant_name = name
        self.transcript.setAccessibleName(f"Assistant conversation with {name}")
        self.composer.setAccessibleName(f"Message {name}")
        self.composer.setPlaceholderText(f"Ask {name} or type “Remind me…”")

    def _rename(self) -> None:
        self.naming.edit(self.transcript.assistant_name, first=False)

    def hideEvent(self, event: QHideEvent) -> None:
        self.naming.hide()
        self.naming.editor.clear()
        super().hideEvent(event)

    def _welcome(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(12)
        layout.addStretch(2)
        layout.addWidget(plain("What’s on your mind?", "assistWelcome"))
        layout.addWidget(
            plain("Ask a question or set a reminder. Everything stays on this PC.", "assistHint")
        )
        layout.addSpacing(12)
        self.example = button("Remind me in 10 minutes to stretch", self._suggest, "assistExample")
        layout.addWidget(self.example)
        self.repeat_example = button(
            "Remind me every Monday at 9am to plan my week", self._suggest_repeat, "assistExample"
        )
        layout.addWidget(self.repeat_example)
        layout.addStretch(3)
        return box

    def _suggest(self) -> None:
        self.composer.setPlainText(self.example.text())
        self.composer.setFocus()

    def _suggest_repeat(self) -> None:
        self.composer.setPlainText(self.repeat_example.text())
        self.composer.setFocus()

    def _composer(self, layout: QVBoxLayout) -> None:
        surface = QFrame()
        surface.setObjectName("assistComposer")
        inner = QVBoxLayout(surface)
        inner.setContentsMargins(14, 10, 14, 12)
        self.composer = Composer()
        self.composer.setObjectName("assistEditor")
        self.set_name(self.transcript.assistant_name)
        self.composer.submitted.connect(self.submit_requested.emit)
        self.composer.textChanged.connect(self.input_changed)
        inner.addWidget(self.composer)
        actions = QHBoxLayout()
        self.add = button("+  Reminder", self.reminder_requested.emit)
        actions.addWidget(self.add)
        actions.addStretch()
        self.send = button("Send", self.submit_requested.emit, "assistPrimary")
        actions.addWidget(self.send)
        inner.addLayout(actions)
        layout.addWidget(surface)
        self.footer = plain("", "assistHint")
        self.footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.footer)

    def input_changed(self) -> None:
        empty = not self.composer.toPlainText()
        self.example.setEnabled(empty)
        self.repeat_example.setEnabled(empty)
        self.send.setEnabled(bool(self.composer.toPlainText().strip()) and self.live is None)

    def _activity(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("assistPanel")
        layout = QVBoxLayout(frame)
        layout.setSpacing(14)
        layout.setContentsMargins(18, 18, 12, 18)
        layout.addWidget(label("Activity", "assistTitle"))
        self.activity = Feed("Upcoming and delivered reminders")
        layout.addWidget(self.activity, 1)
        layout.addWidget(
            plain(
                "If the PC sleeps or the app closes, missed reminders appear here when it’s running again.",
                "assistHint",
            )
        )
        return frame

    def warn(self, message: str) -> None:
        self.notice.setText(message)
        self.notice.setVisible(bool(message))

    def _toggle(self) -> None:
        self._expanded = self.toggle.isChecked()
        self._arrange()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()

    def _arrange(self) -> None:
        narrow = self.width() < PANEL_BREAKPOINT
        expanded = self._expanded if self._expanded is not None else not narrow
        self.panel.setMaximumWidth(16777215 if narrow else 300)
        self.panel.setMinimumWidth(0 if narrow else 285)
        self.chat.setVisible(not (narrow and expanded))
        self.panel.setVisible(expanded)
        self.toggle.setChecked(expanded)
        self.toggle.setText("Back to chat" if narrow and expanded else "Activity")
