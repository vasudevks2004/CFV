"""Exercise the desktop controls against synthetic profiles and a controllable local model."""

import sqlite3
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest
from PySide6.QtCore import QDate, Qt, QTime, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox, QPushButton

from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.storage import Store
from local_foundry.ui.adapters import assistants
from local_foundry.ui.views.assistant_dialogs import MemoryDialog, ReminderDialog

NOW = datetime(2027, 2, 1, 7, 0, tzinfo=UTC)


@pytest.fixture
def desktop(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(assistants, "_now", lambda: NOW)
    monkeypatch.setattr(assistants, "_local_zone", lambda: "UTC")
    for name in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, name, lambda self: None)
    windows = []

    def launch():
        window = Window(Config(home=tmp_path / "local", project_root=tmp_path / "projects"))
        qtbot.addWidget(window)
        windows.append(window)
        window.show()
        assert window.pages.currentIndex() == 0
        window.nav.setCurrentRow(8)
        qtbot.wait(20)
        assert window.pages.currentWidget() is window.assistants.page
        return window

    yield launch
    for window in windows:
        if not window.closing:
            if window.worker and window.worker.isRunning():
                window.stop_task()
                qtbot.waitUntil(lambda: not window.worker.isRunning())  # noqa: B023
            window.close()


def _texts(view):
    return "\n".join(label.text() for label in view.findChildren(QLabel) if label.isVisible())


def _send(window, text):
    page = window.assistants.page
    page.composer.setPlainText(text)
    page.send.click()


def _dialog(click, interact):
    # Close the dialog even on an assertion failure so the nested event loop always exits.
    def run():
        dialog = QApplication.activeModalWidget()
        try:
            interact(dialog)
        finally:
            if dialog and dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, run)
    click()


def test_inline_card_after_commit_then_edit_cancel_and_restart(desktop, qtbot):
    window = desktop()
    controller = window.assistants
    page = controller.page
    window.composer.setPlainText("existing Chat draft")
    page.example.click()
    assert page.composer.toPlainText().startswith("Remind me")
    assert not controller.inbox.reminders()
    assert controller.flush()
    qtbot.keyClick(page.composer, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: "Reminder saved" in _texts(page.transcript))
    assert not controller.context.draft()
    assert controller.inbox.reminders()[0].request == page.example.text()
    page.composer.setPlainText("another draft")

    def update(dialog):
        assert isinstance(dialog, ReminderDialog)
        assert dialog.title.text() == "stretch"
        dialog.title.setText("Plan next week")
        dialog.zone.setCurrentText("Invalid/zone")
        dialog.submit.click()
        assert dialog.error.isVisible()
        dialog.zone.setCurrentText("Asia/Kolkata")
        dialog.date.setDate(QDate(2027, 2, 2))
        dialog.time.setTime(QTime(8, 30))
        dialog.repeat.setCurrentText("Weekly")
        dialog.submit.click()

    _dialog(page.transcript.findChild(QPushButton, "assistEdit").click, update)
    reminder = controller.inbox.reminders()[0]
    assert reminder.schedule.title == "Plan next week"
    assert reminder.schedule.recurrence == "weekly"
    assert reminder.schedule.due_at == datetime(2027, 2, 2, 3, tzinfo=UTC)
    assert window.composer.toPlainText() == "existing Chat draft"
    window.close()
    reopened = desktop()
    page = reopened.assistants.page
    assert page.composer.toPlainText() == "another draft"
    assert "Asia/Kolkata" in _texts(page.transcript)
    page.activity.findChild(QPushButton, "assistCancel").click()
    qtbot.waitUntil(lambda: "Cancelled" in _texts(page.transcript))
    assert not page.transcript.findChildren(QPushButton, "assistEdit")
    assert reopened.assistants.inbox.reminders()[0].status == "cancelled"
    assert not reopened.assistants.inbox.deliver_due(NOW + timedelta(days=8))


def test_missed_recurring_and_once_while_hidden_then_restart(desktop, monkeypatch, qtbot):
    window = desktop()
    _send(window, "Remind me in 10 seconds to stand")
    _send(window, "Remind me every Monday at 9am to plan my week")
    window.close()
    later = NOW + timedelta(days=22)
    monkeypatch.setattr(assistants, "_now", lambda: later)
    reopened = desktop()
    controller = reopened.assistants
    assert len(controller.inbox.history()) == 2
    assert "Missed" in _texts(controller.page.activity)
    assert "Missed" in _texts(controller.page.transcript)
    assert "Delivered" not in _texts(controller.page.transcript)
    assert "2 reminders" in reopened.statusBar().currentMessage()
    active = controller.inbox.reminders()[-1]
    assert active.schedule.due_at == NOW + timedelta(days=28, hours=2)
    reopened.hide()
    monkeypatch.setattr(assistants, "_now", lambda: active.schedule.due_at)
    controller.timer.setInterval(15)
    qtbot.waitUntil(lambda: len(controller.inbox.history()) == 3)
    assert not controller.inbox.history()[0].missed
    controller.tick()
    assert len(controller.inbox.history()) == 3
    reopened.close()
    assert len(desktop().assistants.inbox.history()) == 3


def test_failed_or_unclear_request_preserves_draft_without_card(desktop, monkeypatch):
    window = desktop()
    controller = window.assistants
    page = controller.page
    _send(window, "Remind me to water plants")
    assert page.notice.isVisible() and not window.worker
    assert "Reminder saved" not in _texts(page.transcript)
    assert not controller.inbox.reminders()

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("private error details")

    with monkeypatch.context() as patch:
        patch.setattr(controller.inbox, "create", fail)
        _send(window, "Remind me in 10 minutes to read")
        assert "Couldn’t save" in page.notice.text() and "private" not in page.notice.text()
        assert page.composer.toPlainText().endswith("read")
        assert not page.transcript.findChildren(QPushButton)
        assert not controller.inbox.reminders()
        patch.setattr(controller.context, "set_draft", fail)
        assert not window.close()
        assert controller.unsaved() == [page.composer.toPlainText()]
    assert controller.flush()
    assert not controller.unsaved()
    page.send.click()
    assert len(controller.inbox.reminders()) == 1


def test_memory_editor_is_explicit_and_persistent(desktop, monkeypatch):
    window = desktop()
    page = window.assistants.page

    def save(dialog):
        assert isinstance(dialog, MemoryDialog)
        dialog.submit.click()
        assert "500" in dialog.status.text()
        dialog.editor.setPlainText("A note")
        dialog.submit.click()
        assert dialog.notes.count() == 1
        dialog.notes.setCurrentRow(0)
        dialog.editor.setPlainText("Revised note")
        dialog.submit.click()
        assert dialog.notes.count() == 1
        dialog.accept()

    _dialog(page.memory.click, save)
    assert not window.store.rows("SELECT * FROM memories")
    window.close()
    reopened = desktop()
    assert reopened.assistants.context.memories()[0].text == "Revised note"

    def delete(dialog):
        dialog.notes.setCurrentRow(0)
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
        dialog.delete.click()
        assert dialog.notes.count() == 1
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
        dialog.delete.click()
        assert dialog.notes.count() == 0

    _dialog(reopened.assistants.page.memory.click, delete)
    assert not reopened.assistants.context.memories()


def test_local_stream_is_separate_and_inert(desktop, monkeypatch, qtbot):
    window = desktop()
    controller = window.assistants
    page = controller.page
    controller.context.save_memory("Small checklists")
    window.composer.setPlainText("leave this draft alone")
    identifier = window.store.conversation("Existing")
    window.conversation_id = identifier
    window.store.message(identifier, "user", "Private Chat")
    seen = []

    def stream(model, messages, cancel, context):
        seen.append((model, messages, context))
        yield {"message": {"content": "Remind me in 2 minutes to "}}
        yield {"message": {"content": "<b>test</b>"}, "done": True}

    monkeypatch.setattr(window.api, "stream", stream)
    _send(window, "Can you give me an example?")
    qtbot.waitUntil(lambda: not window.stop.isVisible() and controller.partial is None)
    assert len(seen) == 1 and seen[0][0] == window.config.model
    assert "Small checklists" in str(seen[0][1]) and "Private Chat" not in str(seen[0][1])
    assert "<b>test</b>" in _texts(page.transcript)
    assert controller.context.messages()[-1].text == "Remind me in 2 minutes to <b>test</b>"
    assert not controller.inbox.reminders()
    assert "test" not in window.logs.toPlainText()
    assert window.composer.toPlainText() == "leave this draft alone"
    assert len(window.store.messages(identifier)) == 1
    window.close()
    assert "<b>test</b>" in _texts(desktop().assistants.page.transcript)


def test_stop_and_runtime_errors_preserve_partial_replies(desktop, monkeypatch, qtbot):
    window = desktop()
    controller = window.assistants
    started = Event()

    def wait(model, messages, cancel, context):
        yield {"message": {"content": "A partial reply"}}
        started.set()
        assert cancel.event.wait(5)
        cancel.check()

    monkeypatch.setattr(window.api, "stream", wait)
    _send(window, "Write a list")
    qtbot.waitUntil(lambda: started.is_set() and controller.partial == "A partial reply")
    assert window.stop.isVisible() and not window.send_button.isEnabled()
    controller.page.composer.setPlainText("unsent")
    window.stop.click()
    qtbot.waitUntil(lambda: controller.partial is None and window.send_button.isEnabled())
    assert controller.context.messages()[-1].text == "A partial reply\n\nReply stopped."
    assert controller.page.composer.toPlainText() == "unsent"

    def fail(*args):
        raise RuntimeError("private model exception")

    monkeypatch.setattr(window.api, "stream", fail)
    _send(window, "Another question")
    qtbot.waitUntil(lambda: controller.partial is None and window.send_button.isEnabled())
    assert "couldn’t finish" in controller.page.notice.text()
    assert "private model exception" not in _texts(controller.page) + window.logs.toPlainText()


def test_manual_editor_and_compact_activity_keep_drafts(desktop, qtbot):
    window = desktop()
    page = window.assistants.page
    page.repeat_example.click()
    draft = page.composer.toPlainText()
    page.example.click()
    assert draft == page.composer.toPlainText()
    assert page.panel.isVisible()
    page.toggle.click()
    assert not page.panel.isVisible()
    window.resize(840, 660)
    for theme in ("light", "dark"):
        window.change_theme(theme)
        qtbot.wait(30)
        assert page.composer.isVisible() and page.composer.width() > 300
        page.toggle.click()
        assert page.panel.isVisible() and not page.chat.isVisible()
        page.toggle.click()
        assert page.chat.isVisible() and not page.panel.isVisible()

    def create(dialog):
        dialog.title.setText("Buy a book")
        dialog.submit.click()
        assert dialog.result() == QDialog.DialogCode.Accepted

    _dialog(page.add.click, create)
    assert page.composer.toPlainText() == draft
    assert window.assistants.inbox.reminders()[0].schedule.title == "Buy a book"
    window.nav.setCurrentRow(2)
    assert window.page_title.text() == "Images"
    window.nav.setCurrentRow(1)
    assert window.page_title.text() == "Work"
    window.nav.setCurrentRow(8)
    assert page.composer.toPlainText() == draft


def test_restore_pre_assistants_backup_reinitializes_tables(desktop, tmp_path, monkeypatch, qtbot):
    archive = tmp_path / "older.sqlite3"
    old = Store(archive)
    old.conversation("An older chat")
    old.close()
    window = desktop()
    _send(window, "Remind me in 1 hour to read")
    window.assistants.context.save_memory("New note")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(archive), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    window.restore_chats()
    qtbot.waitUntil(lambda: not window._restore_in_progress and window.send_button.isEnabled())
    assert not window.assistants.inbox.reminders()
    assert not window.assistants.context.memories()
    assert window.store.rows("SELECT title FROM conversations")[0]["title"] == "An older chat"
    _send(window, "Remind me in 1 hour to stretch")
    assert len(window.assistants.inbox.reminders()) == 1


def test_alerts_are_private_only_after_commit_and_tick_retries(desktop, monkeypatch, qtbot):
    window = desktop()
    controller = window.assistants
    notices = []

    class Tray:
        def showMessage(self, *args):
            notices.append(args)

    _send(window, "Remind me in 20 seconds to check a private note")
    monkeypatch.setattr(assistants, "_now", lambda: NOW + timedelta(seconds=20))
    with monkeypatch.context() as patch:
        patch.setattr(window._state, "tray", Tray())
        window.store.execute(
            "CREATE TEMP TRIGGER fail_write BEFORE INSERT ON assistant_deliveries "
            "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
        )
        controller.tick()
        assert "Retrying" in window.statusBar().currentMessage()
        assert notices == [] and not controller.inbox.history()
        window.store.execute("DROP TRIGGER fail_write")
        controller.tick()
        controller.tick()
    assert len(notices) == 1 and "private note" not in str(notices)
    assert "private note" in window.statusBar().currentMessage()
    assert len(controller.inbox.history()) == 1
    qtbot.waitUntil(lambda: "Delivered" in _texts(controller.page.transcript))


def test_unsaved_reply_retries_without_replaying_model(desktop, monkeypatch, qtbot):
    window = desktop()
    controller = window.assistants
    calls = []

    def stream(*args):
        calls.append(True)
        yield {"message": {"content": "Draft response"}, "done": True}

    monkeypatch.setattr(window.api, "stream", stream)
    window.store.execute(
        "CREATE TEMP TRIGGER fail_reply BEFORE INSERT ON assistant_messages "
        "WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
    )
    _send(window, "What is a stack?")
    qtbot.waitUntil(lambda: window.send_button.isEnabled() and controller.partial is None)
    assert controller.unsaved() == ["Draft response"]
    assert "Draft response" in _texts(controller.page.transcript)
    assert not window.close()
    window.store.execute("DROP TRIGGER fail_reply")
    assert controller.flush()
    assert not controller.unsaved()
    assert controller.context.messages()[-1].text == "Draft response"
    assert len(calls) == 1


def test_history_pagination_and_stale_reminder_actions(desktop, monkeypatch, qtbot):
    from local_foundry.ui.views.assistant_feed import PAGE_SIZE

    window = desktop()
    controller = window.assistants
    page = controller.page
    for index in range(PAGE_SIZE + 1):
        controller.context.append("user", f"question {index}", NOW)
    controller.refresh(bottom=True)
    qtbot.waitUntil(lambda: len(page.transcript.findChildren(QPushButton)) == 1)
    assert "question 0" not in _texts(page.transcript)
    page.transcript.findChild(QPushButton).click()
    qtbot.waitUntil(lambda: "question 0" in _texts(page.transcript))
    _send(window, "Remind me in 5 minutes to play chess")
    item = controller.inbox.reminders()[0]
    controller.inbox.cancel(item.id, NOW)
    controller.cancel(item)
    assert "no longer active" in page.notice.text()
    monkeypatch.setattr(window, "is_busy", lambda: True)
    _send(window, "One more question")
    assert page.composer.toPlainText() == "One more question"
    assert "Wait" in page.notice.text()
