from datetime import UTC
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.events import State
from local_foundry.theme import load_fonts


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    load_fonts()
    instance = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"))
    qtbot.addWidget(instance)
    yield instance
    instance.close()


def test_screens_and_themes(window):
    assert window.pages.count() == 9
    destinations = [
        ("Chat", 0),
        ("Work", 0),
        ("Images", 2),
        ("Memory", 3),
        ("Recipes", 4),
        ("Plugins", 5),
        ("Settings", 6),
        ("Sites", 7),
        ("Assistants", 8),
    ]
    assert window.nav.count() == len(destinations)
    for index, (title, page_index) in enumerate(destinations):
        window.nav.setCurrentRow(index)
        assert window.pages.currentIndex() == page_index
        assert window.page_title.text() == title
        if index < 2:
            assert window.mode.currentText() == ("Chat" if index == 0 else "Work · Plan & draft")
    window.show_workspace()
    assert window.pages.currentIndex() == 1
    assert window.page_title.text() == "Project workspace"
    window.theme_select.setCurrentText("light")
    assert window.store.setting("theme") == "light"
    window.theme_select.setCurrentText("dark")
    assert not window.integrations.enabled["github"]
    assert not window.integrations.enabled["supabase"]


def test_phone_access_restores_only_a_previously_enabled_connection(window):
    import socket

    assert not window.mobile.running
    window.restore_phone_access()
    assert not window.mobile.running
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    window.store.set_setting("phone_connection", {"host": "127.0.0.1", "port": port})
    window.restore_phone_access()
    assert window.mobile.info.url == f"https://127.0.0.1:{port}"
    window.mobile.stop()
    window.store.set_setting("phone_connection", {"host": "8.8.8.8", "port": port})
    window.restore_phone_access()
    assert not window.mobile.running


def test_memory_ui_add_is_explicit_approval(window):
    window.memory_text.setPlainText("Prefer offline tools")
    window.add_memory()
    assert window.memory_list.count() == 1
    assert window.store.rows("SELECT content FROM memories")[0]["content"] == "Prefer offline tools"


def test_memory_screen_edit_and_confirmed_delete(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    window.memory_text.setPlainText("Original memory")
    window.add_memory()
    window.memory_list.setCurrentRow(0)
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *args: ("Edited memory", True))
    window.edit_memory()
    assert window.store.rows("SELECT content FROM memories")[0]["content"] == "Edited memory"
    window.memory_list.setCurrentRow(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    window.delete_memory()
    assert window.memory_list.count() == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    window.delete_memory()
    assert window.memory_list.count() == 0


def test_streaming_chat_and_history(window, qtbot, monkeypatch):
    def stream(*args, **kwargs):
        yield {"message": {"content": "A real "}}
        yield {
            "message": {"content": "test stream."},
            "done": True,
            "eval_count": 4,
            "eval_duration": 1000000,
        }

    monkeypatch.setattr(window.api, "stream", stream)
    window.composer.setPlainText("Hello")
    window.send()
    # Resolve the fixture method when the callback executes, preserving late binding.
    qtbot.waitUntil(lambda: window.send_button.isEnabled(), timeout=10000)  # noqa: PLW0108
    messages = window.store.messages(window.conversation_id)
    assert messages[-1]["content"] == "A real test stream."
    assert window.task_state == State.FINISHED
    assert window.task_status.text() == "Done"
    assert not window.stop.isEnabled()


def test_task_status_comes_only_from_state_events(window):
    window.on_event({"kind": "token", "state": "working", "text": "hello"})
    assert window.task_state == State.IDLE
    window.on_event({"kind": "state", "state": "working", "text": "Generating response"})
    assert window.task_state == State.WORKING
    assert window.task_status.text() == "Working…"
    assert window.task_status.toolTip() == "Generating response"
    assert not hasattr(window, "pet")


def test_actual_stop_button_cancels_worker(window, qtbot, monkeypatch):
    def stream(model, messages, cancel, *args):
        yield {"message": {"content": "Partial response"}}
        while not cancel.event.wait(0.05):
            pass
        cancel.check()

    monkeypatch.setattr(window.api, "stream", stream)
    window.composer.setPlainText("Please keep working")
    window.send()
    qtbot.waitUntil(lambda: window.worker.task.state == State.WORKING)
    qtbot.mouseClick(window.stop, Qt.MouseButton.LeftButton)
    # Resolve the fixture method when the callback executes, preserving late binding.
    qtbot.waitUntil(lambda: window.send_button.isEnabled(), timeout=5000)  # noqa: PLW0108
    assert window.task_state == State.STOPPED
    assert window.store.messages(window.conversation_id)[-1]["status"] == "stopped"


def test_saved_scheduled_recipe_runs_ordered_local_steps(window, qtbot, monkeypatch):
    from datetime import datetime, timedelta

    called = []

    def stream(model, messages, *args, **kwargs):
        called.append(messages[-1]["content"])
        yield {"message": {"content": "Local recipe step done"}}

    monkeypatch.setattr(window.api, "stream", stream)
    recipe = window.recipes.save(
        "Ordered local steps",
        [{"action": "chat", "prompt": "Step one"}, {"action": "chat", "prompt": "Step two"}],
    )
    window.store.set_setting(f"recipe_auto_{recipe}", True)
    window.recipes.scheduler.add_job(
        window.recipes.notify, "date", run_date=datetime.now(UTC) + timedelta(milliseconds=200), args=[recipe]
    )
    qtbot.waitUntil(lambda: len(called) == 2 and window.send_button.isEnabled(), timeout=10000)
    assert called == ["Step one", "Step two"]


def test_scheduled_recipe_preserves_an_unsent_draft(window):
    recipe = window.recipes.save("Scheduled", [{"action": "chat", "prompt": "Scheduled step"}])
    window.store.set_setting(f"recipe_auto_{recipe}", True)
    window.composer.setPlainText("My unsent draft")
    window.recipe_due(recipe)
    assert window.composer.toPlainText() == "My unsent draft"
    assert window.worker is None


def test_sidebar_history_reopens_chat_and_new_chat_restores_welcome(window, qtbot):
    conversation = window.store.conversation("A saved conversation")
    window.store.message(conversation, "user", "A searchable topic")
    window.store.message(conversation, "assistant", "A saved answer")
    window.refresh_history()
    window.nav.setCurrentRow(1)
    window.open_conversation(window.history.item(0))
    assert window.pages.currentIndex() == 0
    assert window.conversation_stack.currentWidget() == window.chat_scroll
    assert window.messages_layout.count() == 2
    assert window.conversation_title.text() == "A saved conversation"
    assert window.history.selectedItems() == [window.history.item(0)]
    window.search.setText("searchable topic")
    assert window.history.count() == 1
    window.search.setText("no matching text")
    assert window.history.count() == 0
    assert window.history_empty.text() == "No matching conversations."
    qtbot.mouseClick(window.new_chat_button, Qt.MouseButton.LeftButton)
    assert window.conversation_id is None
    assert window.messages_layout.count() == 0
    assert window.conversation_stack.currentWidget() == window.empty_state


def test_welcome_suggestion_prepares_request_without_sending(window, qtbot):
    qtbot.mouseClick(window.suggestion_buttons[0], Qt.MouseButton.LeftButton)
    assert window.mode.currentText() == "Work · Plan & draft"
    assert window.composer.toPlainText().startswith("Help me write a clear draft")
    assert window.conversation_id is None
    assert window.worker is None


def test_chat_delete_requires_confirmation_and_clears_search(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    conversation = window.store.conversation("Delete this chat")
    window.store.message(conversation, "user", "distinctdeletedphrase")
    window.refresh_history()
    window.open_conversation(window.history.item(0))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    window.delete_chat()
    assert window.store.messages(conversation)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    window.delete_chat()
    assert window.conversation_id is None
    assert window.history.count() == 0
    assert (
        window.store.rows(
            "SELECT rowid FROM message_search WHERE message_search MATCH 'distinctdeletedphrase'"
        )
        == []
    )


def test_chat_work_switch_and_actual_work_plan(window, qtbot, monkeypatch):
    from tests.test_work_tasks import DraftAPI

    api = DraftAPI()
    monkeypatch.setattr(window.api, "structured", api.structured)
    monkeypatch.setattr(window.api, "stream", api.stream)
    qtbot.mouseClick(
        window.nav.viewport(),
        Qt.MouseButton.LeftButton,
        pos=window.nav.visualItemRect(window.nav.item(1)).center(),
    )
    assert window.mode.currentText() == "Work · Plan & draft"
    window.composer.setPlainText("Write a proposal")
    window.send()
    # Resolve the fixture method when the callback executes, preserving late binding.
    qtbot.waitUntil(lambda: window.send_button.isEnabled(), timeout=10000)  # noqa: PLW0108
    assert "FINISHED  Save the result" in window.work_plan.toPlainText()
    assert list(window.config.project_root.rglob("result.md"))
    assert "A useful draft." in window.store.messages(window.conversation_id)[-1]["content"]
    qtbot.mouseClick(
        window.nav.viewport(),
        Qt.MouseButton.LeftButton,
        pos=window.nav.visualItemRect(window.nav.item(0)).center(),
    )
    assert window.mode.currentText() == "Chat"


def test_telemetry_finishing_after_close_does_not_emit_to_deleted_ui(tmp_path, monkeypatch, qtbot):
    import threading

    started = threading.Event()
    released = threading.Event()
    completed = threading.Event()
    received = []

    def delayed_sample():
        started.set()
        released.wait(2)
        completed.set()
        return {}

    monkeypatch.setattr("local_foundry.app.sample", delayed_sample)
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    # Install the delayed sampler before construction: the normal startup timer
    # must not begin an unrelated hardware sample ahead of this controlled one.
    window = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"))
    qtbot.addWidget(window)
    window.signals.telemetry.connect(received.append)
    window.poll_telemetry()
    qtbot.waitUntil(started.is_set)
    window.close()
    released.set()
    qtbot.waitUntil(completed.is_set)
    qtbot.wait(20)
    assert received == []


def test_ui_screenshot(window, qtbot):
    window.show()
    window.add_message(
        "assistant",
        "Welcome to **naadan.ai**.\n\nEverything starts on your machine. "
        "Choose a local model, ask a question, or build and test a portfolio in your project folder.",
    ).finish()
    qtbot.wait(300)
    target = Path(__file__).resolve().parents[1] / "artifacts/screenshots"
    target.mkdir(parents=True, exist_ok=True)
    assert window.grab().save(str(target / "desktop.png"))
