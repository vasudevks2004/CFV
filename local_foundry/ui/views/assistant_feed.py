"""Present stored reminders separately from generated, plain-text replies."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from local_foundry.assistant_context import Message
from local_foundry.assistant_name import DEFAULT_NAME
from local_foundry.assistant_reminders import Delivery, Reminder
from local_foundry.assistant_schedule import reminder_zone
from local_foundry.ui.read_aloud import ReadAloud, ReadButton
from local_foundry.ui.transcript import TranscriptScroll
from local_foundry.ui.views.assistant_dialogs import REPEAT_NAMES
from local_foundry.ui.widgets import button

PAGE_SIZE = 40


def plain(text: str, style: str = "") -> QLabel:
    view = QLabel()
    view.setObjectName(style)
    view.setTextFormat(Qt.TextFormat.PlainText)
    view.setWordWrap(True)
    view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    view.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    view.setText(text)
    return view


def when(instant: datetime, zone: str) -> str:
    date = instant.astimezone(reminder_zone(zone))
    clock = date.strftime("%I:%M:%S %p" if date.second else "%I:%M %p")
    return f"{date:%a, %d %b %Y} · {clock} · {zone}"


class Feed(TranscriptScroll):
    edit_requested = Signal(object)
    cancel_requested = Signal(object)
    more_requested = Signal()

    def __init__(self, name: str, *, follow: bool = False) -> None:
        super().__init__(follow=follow)
        self.setAccessibleName(name)
        self.assistant_name = DEFAULT_NAME
        self.limit = PAGE_SIZE
        self.reader: ReadAloud | None = None
        self.live_read: ReadButton | None = None
        # Keep the scroll area's content widget stable. Replacing it resets
        # the scroll bar even when a reminder refresh only changes one label.
        canvas = QWidget()
        self.column = QVBoxLayout(canvas)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.setWidget(canvas)
        self.items = self._reset()

    def _reset(self) -> QVBoxLayout:
        parent = QWidget()
        items = QVBoxLayout(parent)
        items.setContentsMargins(0, 4, 10, 6)
        items.setSpacing(16)
        items.setAlignment(Qt.AlignmentFlag.AlignTop)
        if self.column.count() and (item := self.column.takeAt(0)) is not None:
            old = item.widget()
            if old:
                old.setParent(None)
                old.deleteLater()
        self.column.addWidget(parent)
        return items

    def _more(self) -> None:
        self.limit += PAGE_SIZE
        self.more_requested.emit()

    def _card(self, reminder: Reminder, *, compact: bool = False, missed: bool = False) -> None:
        frame = QFrame()
        frame.setObjectName("assistEntry" if compact else "assistCard")
        layout = QVBoxLayout(frame)
        inset = 0 if compact else 16
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.setSpacing(7)
        schedule = reminder.schedule
        active = reminder.status == "active"
        frame.setProperty("active", active)
        state = "Reminder saved" if active else reminder.status.capitalize()
        if missed and reminder.status == "delivered":
            state = "Missed"
        repeat = REPEAT_NAMES[schedule.recurrence]
        if not compact:
            layout.addWidget(plain(f"{state}   ·   {repeat}", "assistAccent" if active else "assistHint"))
        layout.addWidget(plain(schedule.title, "assistSubject"))
        detail = when(schedule.due_at, schedule.timezone)
        layout.addWidget(plain(f"{repeat}  ·  {detail}" if compact else detail, "assistHint"))
        if active:
            actions = QHBoxLayout()
            actions.addWidget(button("Edit", lambda: self.edit_requested.emit(reminder), "assistEdit"))
            actions.addWidget(button("Cancel", lambda: self.cancel_requested.emit(reminder), "assistCancel"))
            actions.addStretch()
            layout.addLayout(actions)
        self.items.addWidget(frame)

    def _message(self, text: str, *, user: bool, live: bool = False) -> QLabel:
        body = plain(text, "assistUser" if user else "assistBody")
        if user:
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(body, 4)
            self.items.addLayout(row)
        else:
            heading = QHBoxLayout()
            heading.addWidget(plain(f"{self.assistant_name}  ·  Local AI", "assistHint"), 1)
            if self.reader:
                read = ReadButton(self.reader, body.text)
                heading.addWidget(read)
                if live:
                    read.hide()
                    self.live_read = read
            self.items.addLayout(heading)
            self.items.addWidget(body)
        return body

    def transcript(
        self,
        messages: list[Message],
        reminders: list[Reminder],
        pending: str | None,
        missed: set[tuple[int, datetime]],
        *,
        bottom: bool,
    ) -> QLabel | None:
        if bottom:
            self.to_end()
        self.items = self._reset()
        entries: list[Message | Reminder] = [*messages, *reminders]
        entries.sort(key=lambda entry: entry.created_at)
        if len(entries) > self.limit:
            self.items.addWidget(button("Show earlier messages", self._more))
        for entry in entries[-self.limit :]:
            if isinstance(entry, Reminder):
                if entry.request:
                    self._message(entry.request, user=True)
                self._card(entry, missed=(entry.id, entry.schedule.due_at) in missed)
            else:
                self._message(entry.text, user=entry.role == "user")
        self.live_read = None
        if pending is None:
            return None
        return self._message(pending or "Thinking…", user=False, live=True)

    def activity(self, reminders: list[Reminder], history: list[Delivery]) -> None:
        self.items = self._reset()
        upcoming = sorted(
            (item for item in reminders if item.status == "active"), key=lambda item: item.schedule.due_at
        )
        self.items.addWidget(plain(f"Upcoming   ·   {len(upcoming)}", "assistSection"))
        if not upcoming:
            self.items.addWidget(plain("No reminders scheduled.", "assistHint"))
        for reminder in upcoming[: self.limit]:
            self._card(reminder, compact=True)
        self.items.addWidget(plain("Recent activity", "assistSection"))
        if not history:
            self.items.addWidget(plain("Delivered and missed reminders will appear here.", "assistHint"))
        for delivery in history[: self.limit]:
            state = "Missed" if delivery.missed else "Delivered"
            row = QVBoxLayout()
            row.setSpacing(5)
            row.addWidget(plain(f"{state}  ·  {delivery.title}", "assistSubject"))
            row.addWidget(plain(when(delivery.due_at, delivery.timezone), "assistHint"))
            self.items.addLayout(row)
        if max(len(upcoming), len(history)) > self.limit:
            self.items.addWidget(button("Show more activity", self._more))
