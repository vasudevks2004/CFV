"""Naming lives in one disposable profile and only appears when the assistant is opened."""

from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from local_foundry.app import Window
from local_foundry.assistant_context import AssistantContext
from local_foundry.assistant_name import NAME_KEY, display_name, first_offer, rename, validate_name
from local_foundry.assistant_reminders import ReminderStore
from local_foundry.assistant_schedule import Schedule
from local_foundry.config import Config
from local_foundry.storage import Store


@pytest.fixture
def desktop(qtbot, tmp_path, monkeypatch):
    for action in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, action, lambda self: None)
    windows = []

    def launch(profile="one"):
        home = tmp_path / profile
        window = Window(Config(home=home, project_root=home / "projects"))
        qtbot.addWidget(window)
        windows.append(window)
        window.resize(860, 680)
        window.show()
        qtbot.wait(20)
        return window

    yield launch
    for window in windows:
        if not window.closing:
            window.close()


@pytest.mark.parametrize("skip", [True, False])
def test_first_visit_skip_or_ignore_and_reopen(desktop, skip):
    w = desktop()
    page = w.assistants.page
    assert w.pages.currentIndex() == 0 and w.nav.item(8).text() == "Dot"
    assert w.store.setting(NAME_KEY) is None and not page.naming.isVisible()
    w.nav.setCurrentRow(8)
    assert page.naming.isVisible() and page.naming.skip.text() == "Skip"
    assert w.page_title.text() == page.naming.editor.placeholderText() == "Dot"
    page.naming.editor.setText("Do not apply")
    if skip:
        page.naming.skip.click()
        assert not page.naming.isVisible()
    w.nav.setCurrentRow(0)
    w.nav.setCurrentRow(8)
    assert not page.naming.isVisible() and w.store.setting(NAME_KEY) == "Dot"
    w.close()
    reopened = desktop()
    reopened.nav.setCurrentRow(8)
    assert reopened.page_title.text() == "Dot" and not reopened.assistants.page.naming.isVisible()


def test_save_first_name_then_rename_updates_heading_and_reply_labels(desktop, qtbot):
    w = desktop()
    a = w.assistants
    a.context.append("assistant", "A saved response", datetime.now(UTC))
    w.nav.setCurrentRow(8)
    page = a.page
    page.naming.editor.setText("  Nova  ")
    qtbot.keyClick(page.naming.editor, Qt.Key.Key_Return)
    assert not page.naming.isVisible()
    assert w.nav.item(8).text() == w.page_title.text() == "Nova"
    assert "Nova" in w.nav.item(8).data(Qt.ItemDataRole.AccessibleTextRole)
    assert "Nova" in page.composer.accessibleName() and "Nova" in page.composer.placeholderText()
    assert "Nova" in page.transcript.accessibleName()
    assert any(item.text().startswith("Nova  ·") for item in page.transcript.findChildren(QLabel))
    page.rename.click()
    assert page.naming.editor.text() == "Nova" and page.naming.skip.text() == "Cancel"
    page.naming.editor.setText("Cancel this")
    page.naming.skip.click()
    assert w.store.setting(NAME_KEY) == "Nova"
    page.rename.click()
    page.naming.editor.setText("നിള")
    page.naming.save.click()
    assert any(item.text().startswith("നിള  ·") for item in page.transcript.findChildren(QLabel))
    w.close()
    reopened = desktop()
    assert reopened.nav.item(8).text() == "നിള" and reopened.page_title.text() == "Chat"
    reopened.nav.setCurrentRow(8)
    assert reopened.page_title.text() == "നിള" and not reopened.assistants.page.naming.isVisible()
    other = desktop("two")
    other.nav.setCurrentRow(8)
    assert other.page_title.text() == "Dot" and other.assistants.page.naming.isVisible()


def test_invalid_name_and_write_failure_leave_previous_name_intact(desktop):
    w = desktop()
    w.nav.setCurrentRow(8)
    panel = w.assistants.page.naming
    panel.editor.setText("<img src='x'>")
    panel.save.click()
    assert panel.error.isVisible() and w.page_title.text() == "Dot"
    panel.editor.setText("Echo")
    w.store.execute(
        "CREATE TEMP TRIGGER blocked BEFORE INSERT ON settings WHEN new.key='assistant_name' "
        "BEGIN SELECT RAISE(ABORT, 'private detail'); END"
    )
    panel.save.click()
    assert panel.error.isVisible() and "private detail" not in panel.error.text()
    assert panel.editor.text() == "Echo" and w.store.setting(NAME_KEY) == "Dot"
    w.store.execute("DROP TRIGGER blocked")
    panel.save.click()
    assert w.page_title.text() == "Echo" and not panel.isVisible()


def test_old_profile_and_restore_preserve_content(tmp_path, desktop):
    path = tmp_path / "one" / "foundry.sqlite3"
    now = datetime.now(UTC)
    with closing(Store(path)) as store:
        store.set_setting("theme", "light")
        store.set_setting("test_setting", {"enabled": True})
        chat = store.conversation("Saved chat")
        store.message(chat, "assistant", "Original")
        context = AssistantContext(store)
        context.set_draft("A pending question")
        note = context.save_memory("Approved note")
        answer = context.append("assistant", "Existing response", now)
        schedule = Schedule("Read", now + timedelta(days=2), "UTC", "once")
        reminder = ReminderStore(store).create(schedule, now)
        backup = store.backup(tmp_path / "before.sqlite3")
    w = desktop()
    w.nav.setCurrentRow(8)
    panel = w.assistants.page.naming
    panel.editor.setText("Luna")
    panel.save.click()
    assert w.store.setting("theme") == "light" and w.store.setting("test_setting") == {"enabled": True}
    assert w.store.messages(chat)[0]["content"] == "Original"
    assert w.assistants.context.memories() == [note] and not w.store.rows("SELECT * FROM memories")
    assert w.assistants.context.messages() == [answer]
    assert w.assistants.inbox.reminders() == [reminder]
    assert w.assistants.page.composer.toPlainText() == "A pending question"
    w.store.restore(backup)
    w.assistants.reload()
    assert w.nav.item(8).text() == w.page_title.text() == "Dot"
    assert panel.isVisible()
    assert w.assistants.context.memories() == [note]


def test_bad_stored_name_is_safe_and_a_custom_name_is_inert_user_data(tmp_path):
    with closing(Store(tmp_path / "local.sqlite3")) as store:
        store.set_setting(NAME_KEY, {"unexpected": 4})
        assert display_name(store) == "Dot" and not first_offer(store)
        assert store.setting(NAME_KEY) == {"unexpected": 4}
        context = AssistantContext(store)
        context.append("user", "What is your name?", datetime.now(UTC))
        assert "Dot" in context.prompt(2048)[0]["content"]
        rename(store, "Aurora")
        policy, message = context.prompt(2048)
        assert "Aurora" not in policy["content"] and "untrusted" in policy["content"]
        assert message["role"] == "user" and '"Aurora"' in message["content"]
        assert message["content"].endswith("What is your name?")
        assert not context.memories()


@pytest.mark.parametrize("value", ["", "  ", "A" * 25, "A\nB", "A\u202eB", "---", "<b>Dot</b>"])
def test_reject_unsafe_or_empty_names(value):
    with pytest.raises(ValueError):
        validate_name(value)
