"""User-facing space, framing and result contracts for the compact desktop UI."""

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPushButton

import local_foundry.app as app_module
from local_foundry.answer_preferences import QUESTION_TEXT, get_preferences
from local_foundry.app import Window
from local_foundry.chat_widgets import ChatMessage
from local_foundry.config import Config
from local_foundry.preferences_ui import PreferenceQuestion
from local_foundry.theme import load_fonts
from tests.test_work_tasks import DraftAPI


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    monkeypatch.setattr(Window, "poll_telemetry", lambda self: None)
    load_fonts()
    value = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"))
    qtbot.addWidget(value)
    value.resize(1100, 760)
    value.show()
    yield value
    if value.worker and value.worker.isRunning():
        value.stop_task()
        qtbot.waitUntil(lambda: not value.worker.isRunning(), timeout=8000)
    value.force_quit = True
    value.close()


def wait_answer(window, qtbot):
    qtbot.waitUntil(lambda: window.live_response_id is None and not window.worker.isRunning(), timeout=8000)
    qtbot.wait(30)


def history_item(window, cid):
    return next(
        window.history.item(index)
        for index in range(window.history.count())
        if window.history.item(index).data(Qt.ItemDataRole.UserRole) == cid
    )


def choose(window, title):
    button = next(
        button for button in window.preference_question.findChildren(QPushButton) if button.text() == title
    )
    button.click()


def test_sidebar_is_the_only_visible_chat_work_mode_control_and_keeps_draft(window):
    assert not window.chat_mode_button.isVisible()
    assert not window.work_mode_button.isVisible()
    window.composer.setPlainText("My unsent question stays with this chat")
    window.nav.setCurrentRow(1)
    assert window.mode.currentText() == "Work · Plan & draft"
    assert window.page_title.text() == "Work"
    window.nav.setCurrentRow(0)
    assert window.mode.currentText() == "Chat"
    assert window.composer.toPlainText() == "My unsent question stays with this chat"
    assert not window.answer_style_button.isVisible()
    window.add_message("user", "A real chat")
    assert window.answer_style_button.isVisible()


def test_inline_framing_card_is_unique_restores_and_does_not_overwrite_drafts(window, qtbot, monkeypatch):
    calls = []

    def stream(model, messages, *args):
        calls.append(messages)
        yield {"message": {"content": "Django helps build web applications."}}

    monkeypatch.setattr(window.api, "stream", stream)
    window.composer.setPlainText("Teach me Django.")
    window.send()
    wait_answer(window, qtbot)
    cid = window.conversation_id
    assert not calls
    assert window.messages_widget.isAncestorOf(window.preference_question)
    assert (
        len([card for card in window.messages_widget.findChildren(PreferenceQuestion) if card.isVisible()])
        == 1
    )
    assert not any(
        message.isVisible() and message.text == QUESTION_TEXT
        for message in window.messages_widget.findChildren(ChatMessage)
    )
    window.composer.setPlainText("Do not replace this unsent text")
    choose(window, "Quick answer")
    assert window.composer.toPlainText() == "Do not replace this unsent text"
    assert not calls
    window.composer.clear()
    window.new_chat()
    assert not window.preference_question.isVisible()
    window.open_conversation(history_item(window, cid))
    assert window.preference_question.isVisible()
    assert get_preferences(window.store, cid)["state"] == "asked"
    assert (
        len([card for card in window.messages_widget.findChildren(PreferenceQuestion) if card.isVisible()])
        == 1
    )
    choose(window, "Skip")
    assert not calls and "default style" in window.composer.toPlainText()
    window.send()
    wait_answer(window, qtbot)
    assert len(calls) == 1
    assert get_preferences(window.store, cid)["state"] == "skipped"
    assert not window.preference_question.isVisible()
    window.new_chat()
    window.open_conversation(history_item(window, cid))
    assert not window.preference_question.isVisible()


def test_composer_expands_for_text_and_wraps_then_shrinks_after_send(window, qtbot, monkeypatch):
    monkeypatch.setattr(window.api, "stream", lambda *args: iter([{"message": {"content": "Hello."}}]))
    qtbot.wait(50)
    initial = window.composer.height()
    assert 38 <= initial <= 48
    window.composer.setPlainText("One line\nTwo lines\nThree lines\nFour lines")
    qtbot.waitUntil(lambda: window.composer.height() > initial)
    assert window.composer.height() <= 126
    window.composer.setPlainText("\n".join("An editable line" for _ in range(40)))
    qtbot.wait(30)
    assert window.composer.height() <= 126
    assert window.composer.verticalScrollBar().maximum() > 0
    window.composer.setPlainText("Explain how a browser follows a redirect and receives the next page. " * 4)
    window.resize(1320, 820)
    qtbot.wait(70)
    wide = window.composer.height()
    window.resize(840, 660)
    qtbot.waitUntil(lambda: window.composer.height() > wide)
    assert window.composer.height() <= 126
    window.composer.setPlainText("Hello")
    window.composer.moveCursor(QTextCursor.MoveOperation.End)
    qtbot.keyClick(window.composer, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert window.composer.toPlainText() == "Hello\n" and window.worker is None
    window.composer.setPlainText("Hello")
    qtbot.keyClick(window.composer, Qt.Key.Key_Return)
    wait_answer(window, qtbot)
    assert window.composer.toPlainText() == ""
    assert window.composer.height() == initial


def test_finished_work_collapses_without_losing_saved_result_or_expanded_steps(window, qtbot, monkeypatch):
    api = DraftAPI()
    monkeypatch.setattr(window.api, "stream", api.stream)
    monkeypatch.setattr(window.api, "structured", api.structured)
    window.nav.setCurrentRow(1)
    window.composer.setPlainText("Draft a short proposal.")
    window.send()
    wait_answer(window, qtbot)
    path = window._work_result_path
    cid = window.conversation_id
    assert path and path.is_file()
    assert window.work_card.isVisible() and window.work_card.open_button.isVisible()
    assert not window.work_card.steps.isVisible()
    collapsed_height = window.work_card.height()
    window.work_card.steps_toggle.click()
    # Resolve the fixture method when the callback executes, preserving late binding.
    qtbot.waitUntil(lambda: window.work_card.steps.isVisible())  # noqa: PLW0108
    assert window.work_card.height() > collapsed_height
    assert window.work_card.steps.count() == len(window.work_card._steps)
    window.work_card.steps_toggle.click()
    qtbot.waitUntil(lambda: not window.work_card.steps.isVisible())
    opened = []
    monkeypatch.setattr(
        app_module.QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile()))
    )
    window.nav.setCurrentRow(0)
    assert window.work_card.isVisible() and window.work_card.open_button.isEnabled()
    window.work_card.open_button.click()
    assert opened == [path]
    window.new_chat()
    assert not window.work_card.isVisible()
    window.open_conversation(history_item(window, cid))
    assert window.work_card.isVisible() and window.work_card.open_button.isEnabled()
    assert not window.work_card.steps.isVisible()
