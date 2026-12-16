"""Exercise the exact Chat controls on a scratch database and fake offline voice."""

from unittest.mock import Mock

from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton

from local_foundry.storage import Store
from local_foundry.ui.exact_chat_actions import ExactChatActions
from local_foundry.ui.read_aloud import ReadAloud


def _scratch(qtbot, tmp_path):
    window = QMainWindow()
    qtbot.addWidget(window)
    window.store = Store(tmp_path / "chat.sqlite")
    window.conversation_id = window.store.conversation("Visible")
    window.is_busy = Mock(return_value=False)
    window.stop = QPushButton("Stop", window)
    window.retry_button = QPushButton("Retry", window)
    window.answer_style_button = QPushButton("Answer style: Detailed", window)
    window.stop_task = Mock()
    window.retry_last_message = Mock()
    window.edit_answer_preferences = Mock()
    voice = Mock()
    voice.done.return_value = False
    window.reader = ReadAloud(window, lambda: voice)
    return window, voice


def test_chat_actions_scope_copy_and_offline_speech(qtbot, tmp_path, monkeypatch):
    window, voice = _scratch(qtbot, tmp_path)
    clipboard = Mock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    reply = window.store.message(window.conversation_id, "assistant", "Real reply")
    working = window.store.message(window.conversation_id, "assistant", "Incomplete", "working")
    user = window.store.message(window.conversation_id, "user", "Question")
    other_conv = window.store.conversation("Other")
    other = window.store.message(other_conv, "assistant", "Other reply")
    actions = ExactChatActions(window)
    for key in (str(other), "9" * 19, "-1", "bad", str(working)):
        assert actions.dispatch("chat-copy", key)
        assert actions.dispatch("chat-read", key)
    clipboard.setText.assert_not_called()
    voice.speak.assert_not_called()
    actions.dispatch("chat-copy", str(reply))
    clipboard.setText.assert_called_once_with("Real reply")
    actions.dispatch("chat-read", str(user))
    voice.speak.assert_not_called()
    actions.dispatch("chat-read", str(reply))
    voice.speak.assert_called_once_with("Real reply")
    assert actions.state()["speaking"] == str(reply)
    actions.dispatch("chat-read", str(reply))
    voice.stop.assert_called_once_with()
    assert actions.state()["speaking"] is None
    actions.dispatch("chat-read", str(reply))
    window.conversation_id = other_conv
    assert actions.state()["speaking"] is None
    assert voice.stop.call_count == 2


def test_chat_actions_reuse_native_style_stop_retry_without_looser_guards(qtbot, tmp_path):
    window, _voice = _scratch(qtbot, tmp_path)
    actions = ExactChatActions(window)
    assert not actions.dispatch("unsupported", "")
    assert actions.dispatch("chat-answer-style", "unexpected")
    window.edit_answer_preferences.assert_not_called()
    actions.dispatch("chat-answer-style", "")
    window.edit_answer_preferences.assert_called_once_with()
    assert actions.state()["answer_style"] == "Answer style: Detailed"

    window.stop.hide()
    window.retry_button.hide()
    actions.dispatch("chat-retry", "")
    window.retry_last_message.assert_not_called()
    window.retry_button.show()
    assert actions.state()["can_retry"]
    actions.dispatch("chat-retry", "")
    window.retry_last_message.assert_called_once_with()

    window.is_busy.return_value = True
    actions.dispatch("chat-stop", "")
    window.stop_task.assert_not_called()
    window.stop.show()
    assert actions.state()["can_stop"]
    assert not actions.state()["can_retry"]
    actions.dispatch("chat-stop", "")
    window.stop_task.assert_called_once_with()
