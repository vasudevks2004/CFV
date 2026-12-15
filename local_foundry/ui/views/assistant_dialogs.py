"""Explicit, local-only editors. A failed write leaves the form available."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, available_timezones

from PySide6.QtCore import QDate, Qt, QTime
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from local_foundry.assistant_context import AssistantContext
from local_foundry.assistant_schedule import Schedule, local_due
from local_foundry.ui.widgets import button, label

REPEAT_NAMES = {"once": "Once", "daily": "Daily", "weekdays": "Weekdays", "weekly": "Weekly"}
WRITE_ERROR = "Couldn’t save on this PC. Check free space and try again."


class ReminderDialog(QDialog):
    def __init__(
        self,
        owner: QWidget,
        now: datetime,
        zone: str,
        save: Callable[[Schedule], None],
        current: Schedule | None = None,
    ) -> None:
        super().__init__(owner)
        self.setObjectName("assistReminder")
        self.save = save
        heading = "Edit reminder" if current else "New reminder"
        self.setWindowTitle(heading)
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(label(heading, "assistTitle"))
        start = current.due_at if current else (now + timedelta(hours=1)).replace(second=0, microsecond=0)
        zone = current.timezone if current else zone
        self._fields(layout, start.astimezone(ZoneInfo(zone)), zone)
        if current:
            self.title.setText(current.title)
            self.repeat.setCurrentIndex(self.repeat.findData(current.recurrence))
        layout.addWidget(label("Keep this PC on and naadan.ai running for on-time delivery.", "assistHint"))
        self.error = label("", "assistError")
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(button("Discard" if current else "Cancel", self.reject))
        self.submit = button("Save changes" if current else "Save reminder", self._submit, "assistPrimary")
        self.submit.setDefault(True)
        buttons.addWidget(self.submit)
        layout.addLayout(buttons)

    def _fields(self, layout: QVBoxLayout, start: datetime, zone: str) -> None:
        fields = QFormLayout()
        fields.setSpacing(12)
        fields.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.title = QLineEdit()
        self.title.setPlaceholderText("What should I remind you about?")
        self.date = QDateEdit(QDate(start.year, start.month, start.day))
        self.date.setCalendarPopup(True)
        self.date.calendarWidget().setObjectName("assistCalendar")
        self.date.setDisplayFormat("ddd, d MMM yyyy")
        self.time = QTimeEdit(QTime(start.hour, start.minute, start.second))
        self.time.setDisplayFormat("hh:mm:ss AP" if start.second else "hh:mm AP")
        self.zone = QComboBox()
        self.zone.setEditable(True)
        self.zone.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zone.addItems(sorted(available_timezones() | {zone}))
        self.zone.setCurrentText(zone)
        self.repeat = QComboBox()
        for key, name in REPEAT_NAMES.items():
            self.repeat.addItem(name, key)
        for name, field in (
            ("Reminder", self.title),
            ("First date", self.date),
            ("Time", self.time),
            ("Time zone", self.zone),
            ("Repeat", self.repeat),
        ):
            field.setAccessibleName(name)
            fields.addRow(name, field)
        layout.addLayout(fields)

    def _submit(self) -> None:
        try:
            zone = self.zone.currentText().strip()
            if self.zone.findText(zone) < 0:
                raise ValueError("Choose a time zone from the list.")
            day, clock = self.date.date(), self.time.time()
            wall = datetime(day.year(), day.month(), day.day(), clock.hour(), clock.minute(), clock.second())
            due = local_due(wall, zone)
            self.save(Schedule(self.title.text().strip(), due, zone, self.repeat.currentData()))
        except (ValueError, sqlite3.Error, OSError) as error:
            self.error.setText(str(error) if isinstance(error, ValueError) else WRITE_ERROR)
            self.error.show()
            return
        self.accept()


class MemoryDialog(QDialog):
    def __init__(self, owner: QWidget, context: AssistantContext) -> None:
        super().__init__(owner)
        self.setObjectName("assistMemory")
        self.context = context
        self.setWindowTitle("Assistant memory")
        self.resize(480, 500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(label("Assistant memory", "assistTitle"))
        layout.addWidget(
            label(
                "Only notes you save here enter this memory. They stay on this PC. "
                "Assistants uses recent notes as space allows.",
                "assistHint",
            )
        )
        self.notes = QListWidget()
        self.notes.setAccessibleName("Saved assistant notes")
        self.notes.setWordWrap(True)
        self.notes.currentItemChanged.connect(self._select)
        layout.addWidget(self.notes, 1)
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName("Memory note")
        self.editor.setPlaceholderText("For example, I prefer a short checklist.")
        self.editor.setMaximumHeight(104)
        layout.addWidget(self.editor)
        self.status = label("", "assistHint")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.new = button("New note", self._new)
        self.delete = button("Forget", self._forget)
        self.submit = button("Save note", self._save, "assistPrimary")
        row.addWidget(self.new)
        row.addWidget(self.delete)
        row.addStretch()
        row.addWidget(button("Done", self.accept))
        row.addWidget(self.submit)
        layout.addLayout(row)
        self._reload()

    def _reload(self) -> None:
        self.notes.clear()
        for memory in self.context.memories():
            item = QListWidgetItem(memory.text)
            item.setData(Qt.ItemDataRole.UserRole, memory.id)
            self.notes.addItem(item)
        self._new()

    def _new(self) -> None:
        self.notes.setCurrentRow(-1)
        self._select(None)
        self.editor.setFocus()

    def _select(self, item: QListWidgetItem | None) -> None:
        self.editor.setPlainText(item.text() if item else "")
        self.delete.setEnabled(item is not None)
        self.submit.setText("Save changes" if item else "Save note")
        self.status.setText("Up to 500 characters per note.")

    def _save(self) -> None:
        item = self.notes.currentItem()
        try:
            self.context.save_memory(
                self.editor.toPlainText(), item.data(Qt.ItemDataRole.UserRole) if item else None
            )
        except (ValueError, sqlite3.Error, OSError) as error:
            self.status.setText(str(error) if isinstance(error, ValueError) else WRITE_ERROR)
            return
        self._reload()
        self.status.setText("Saved on this PC.")

    def _forget(self) -> None:
        if (
            QMessageBox.question(
                self,
                "Forget this note?",
                "Remove this note from Assistant memory? Past replies stay in the chat.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.context.forget(self.notes.currentItem().data(Qt.ItemDataRole.UserRole))
        except (ValueError, sqlite3.Error, OSError):
            self.status.setText(WRITE_ERROR)
            return
        self._reload()
        self.status.setText("Note removed.")
