"""Bind local reminders and assistant chat to the desktop without crossing chat boundaries."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfoNotFoundError

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import QDialog, QSystemTrayIcon
from tzlocal import get_localzone_name

from local_foundry import preview
from local_foundry.assistant_context import AssistantContext, validate_prompt
from local_foundry.assistant_intent import parse_reminder
from local_foundry.assistant_name import display_name, first_offer, rename
from local_foundry.assistant_reminders import Delivery, Reminder, ReminderStore
from local_foundry.assistant_schedule import Schedule, reminder_zone
from local_foundry.ui.adapters.assistant_reply import AssistantRelay
from local_foundry.ui.views.assistant_dialogs import WRITE_ERROR, MemoryDialog, ReminderDialog
from local_foundry.ui.views.assistants import AssistantsPage

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def _now() -> datetime:
    return datetime.now(UTC)


def _local_zone() -> str:
    try:
        return reminder_zone(get_localzone_name()).key
    except (ZoneInfoNotFoundError, ValueError, OSError, RuntimeError):
        return "UTC"


class Assistants:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.page = page = AssistantsPage()
        page.transcript.reader = window.reader
        self.zone = _local_zone()
        self.partial: str | None = None
        self._display_pending = False
        self.pending: str | None = None
        self.dirty = False
        self.ready = False
        self.offer_checked = False
        self.timer = QTimer(window)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.tick)
        self.drafts = QTimer(window)
        self.drafts.setSingleShot(True)
        self.drafts.setInterval(300)
        self.drafts.timeout.connect(self.flush)
        page.submit_requested.connect(self.submit_desktop)
        page.memory_requested.connect(self.memory)
        page.reminder_requested.connect(self.editor)
        page.naming.save_requested.connect(self._save_name)
        page.composer.textChanged.connect(self._changed)
        for feed in (page.transcript, page.activity):
            feed.edit_requested.connect(self.editor)
            feed.cancel_requested.connect(self.cancel)
            feed.more_requested.connect(self.refresh)

    def start(self) -> None:
        self.reload()
        self.timer.start()

    def reload(self) -> None:
        self.ready = False
        self.offer_checked = False
        self.page.naming.hide()
        self.drafts.stop()
        self.page.setEnabled(False)
        try:
            self.context = AssistantContext(self.window.store, self.window.approvals)
            self.inbox = ReminderStore(self.window.store)
            self._show_name(display_name(self.window.store))
            self._set_text(self.context.draft())
        except (sqlite3.Error, OSError):
            self.page.warn("Assistants couldn’t open local storage. Check free space and reopen this page.")
            return
        self.ready = True
        self.page.setEnabled(True)
        self.page.warn("")
        self.tick()
        if self.window.pages.currentWidget() is self.page:
            self._offer_name()
            self.refresh(bottom=True)

    def stop(self) -> None:
        self.drafts.stop()
        self.timer.stop()

    def open(self) -> None:
        if self.window._restore_in_progress:
            return
        if not self.ready:
            self.reload()
        self._offer_name()
        self.page.model.setText("Local AI   /   " + self.window.config.model)
        self.page.footer.setText(f"{self.zone}   ·   Keep this PC on and naadan.ai running for reminders.")
        self.refresh()
        self.page.composer.setFocus()

    def _show_name(self, name: str) -> None:
        self.page.set_name(name)
        item = self.window.nav.item(self.window.pages.indexOf(self.page))
        item.setText(name)
        item.setToolTip(f"Assistants · {name}")
        item.setData(Qt.ItemDataRole.AccessibleTextRole, f"Assistants · {name}")
        if self.window.pages.currentWidget() is self.page:
            self.window.page_title.setText(name)

    def _offer_name(self) -> None:
        if not self.ready or self.offer_checked:
            return
        self.offer_checked = True
        try:
            if first_offer(self.window.store):
                self.page.naming.edit(self.page.transcript.assistant_name, first=True)
        except (sqlite3.Error, OSError):
            self.page.warn(WRITE_ERROR)

    def _save_name(self, value: str) -> None:
        if not self.ready or self.window._restore_in_progress:
            return
        try:
            name = rename(self.window.store, value)
        except ValueError as error:
            self.page.naming.warn(str(error))
            return
        except (sqlite3.Error, OSError):
            self.page.naming.warn(WRITE_ERROR)
            return
        self.page.naming.dismiss()
        self._show_name(name)
        self.refresh()

    def refresh(self, *, bottom: bool = False) -> None:
        if not self.ready or self.window._restore_in_progress:
            return
        try:
            reminders = self.inbox.reminders()
            messages = self.context.messages()
            history = self.inbox.history()
            self.page.activity.activity(reminders, history)
            pending = self.pending if self.pending is not None else self.partial
            missed = {(event.reminder_id, event.due_at) for event in history if event.missed}
            self.page.live = self.page.transcript.transcript(
                messages, reminders, pending, missed, bottom=bottom
            )
            show_chat = bool(messages or reminders or pending is not None)
            self.page.stack.setCurrentWidget(self.page.transcript if show_chat else self.page.welcome)
            self.page.input_changed()
        except (sqlite3.Error, OSError, ValueError):
            self.page.warn("Couldn’t read Assistants data. Reopen this page to refresh the saved results.")

    def tick(self) -> None:
        if self.window.closing or self.window._restore_in_progress or not self.ready:
            return
        try:
            due = self.inbox.deliver_due(_now())
        except (sqlite3.Error, OSError, ValueError):
            self.window.statusBar().showMessage(
                "Reminder delivery paused. Check local storage. Retrying…", 4000
            )
            return
        if due:
            self._notify(due)
            if self.window.pages.currentWidget() is self.page:
                self.refresh()

    def _notify(self, due: list[Delivery]) -> None:
        count = len(due)
        title = "Missed reminder" if due[0].missed else "Reminder"
        notice = f"{title} · {due[0].title}" if count == 1 else f"{count} reminders in Assistants"
        self.window.statusBar().showMessage(notice, 30000)
        if self.window.tray:
            # Windows may show this alert on the lock screen. Keep task titles in the app.
            summary = f"{title} · Open Activity for details." if count == 1 else notice
            self.window.tray.showMessage(
                "naadan.ai · Assistants", summary, QSystemTrayIcon.MessageIcon.Information, 10000
            )

    def _set_text(self, text: str) -> None:
        self.drafts.stop()
        with QSignalBlocker(self.page.composer):
            self.page.composer.setPlainText(text)
        self.dirty = False
        self.page.input_changed()

    def _changed(self) -> None:
        self.dirty = True
        self.drafts.start()

    def flush(self) -> bool:
        if self.window.closing or self.window._restore_in_progress:
            return True
        try:
            if self.dirty:
                self.context.set_draft(self.page.composer.toPlainText())
                self.dirty = False
            if self.pending is not None:
                self.context.append("assistant", self.pending, _now())
                if self.page.live is not None:
                    self.page.live.setText(self.pending)
                    if self.page.transcript.live_read:
                        self.page.transcript.live_read.show()
                    self.page.live = None
                    self.page.input_changed()
                self.pending = None
        except (sqlite3.Error, OSError):
            self.page.warn(WRITE_ERROR)
            self.window.statusBar().showMessage(WRITE_ERROR, 10000)
            return False
        return True

    def unsaved(self) -> list[str]:
        values = [self.page.composer.toPlainText()] if self.dirty else []
        if self.pending:
            values.append(self.pending)
        return values

    def submit_desktop(self) -> None:
        self.submit(desktop_intent=True)

    def submit(self, *, desktop_intent: bool = False) -> None:
        text = self.page.composer.toPlainText().strip()
        if not text or self.partial is not None or not self.ready or self.window._restore_in_progress:
            return
        if self.pending is not None and not self.flush():
            return
        try:
            now = _now()
            schedule = parse_reminder(text, now, self.zone)
            if schedule:
                self.inbox.create(schedule, now, text, clear_draft=True)
                self._set_text("")
            else:
                self._ask(text, now, desktop_intent=desktop_intent)
        except (ValueError, RuntimeError) as error:
            self.page.warn(str(error))
            return
        except (sqlite3.Error, OSError):
            self.page.warn(WRITE_ERROR)
            return
        self.page.warn("")
        self.refresh(bottom=True)

    def _ask(self, text: str, now: datetime, *, desktop_intent: bool = False) -> None:
        from local_foundry.ui.adapters.stark_actions import handle_exact, recognizes

        validate_prompt(text, self.window.config.context)
        if self.window.is_busy():
            raise ValueError("Wait for the current task to finish or use Stop.")
        with self.window.mobile.desktop_guard():
            self.context.append("user", text, now, clear_draft=True)
            self._set_text("")
            if desktop_intent and not preview.active() and recognizes(text):
                try:
                    result = handle_exact(self.window, text, self.window.config.home)
                except (OSError, RuntimeError, ValueError):
                    result = "I couldn't verify the action. Check its target before trying again."
                self.pending = result or "The desktop action was not recognized."
                self.flush()
                return
            relay = AssistantRelay(self.window)
            self.partial = ""
            if not self.window.start_job(relay.generate, relay=relay):
                relay.deleteLater()
                self.partial = None
                self.refresh(bottom=True)
                raise ValueError("Couldn’t start the local model. Your message is saved.")

    def receive(self, chunk: str) -> None:
        if self.partial is None or not chunk:
            return
        self.partial += chunk
        self._display_pending = True
        if not self.window.stream_timer.isActive():
            self.window.stream_timer.start()

    def flush_display(self) -> None:
        if self._display_pending and self.partial is not None and self.page.live is not None:
            self.page.live.setText(self.partial)
        self._display_pending = False

    def finish(self, problem: str = "") -> None:
        self._display_pending = False
        answer = self.partial or ""
        self.partial = None
        self.pending = f"{answer}\n\n{problem}".strip() if problem else answer
        self.page.warn(problem)
        if not self.flush() and self.page.live:
            self.page.live.setText(self.pending or "")

    def editor(self, item: Reminder | None = None) -> None:
        def save(schedule: Schedule) -> None:
            if item is None:
                self.inbox.create(schedule, _now())
            else:
                self.inbox.edit(item.id, schedule, _now())

        dialog = ReminderDialog(self.page, _now(), self.zone, save, item.schedule if item else None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.page.warn("")
            self.refresh(bottom=item is None)
        dialog.deleteLater()

    def cancel(self, item: Reminder) -> None:
        try:
            self.inbox.cancel(item.id, _now())
            self.page.warn("")
        except (ValueError, sqlite3.Error, OSError) as error:
            self.page.warn(str(error) if isinstance(error, ValueError) else WRITE_ERROR)
        self.refresh()

    def memory(self) -> None:
        dialog = MemoryDialog(self.page, self.context)
        dialog.exec()
        dialog.deleteLater()
