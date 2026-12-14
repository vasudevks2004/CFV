"""Capture the public Window contracts before page/controller extraction.

All profiles and generated results are temporary. Startup probes and model
responses are controlled; no installed profile or running backend is changed.
"""

import json
import sqlite3
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.events import State
from local_foundry.theme import load_fonts
from local_foundry.update_activation import ActivationStatus, ReleaseIdentity


@pytest.fixture
def characterized_window(qtbot, tmp_path, monkeypatch):
    for method in ("refresh_models", "poll_telemetry", "restore_phone_access", "check_health"):
        monkeypatch.setattr(Window, method, lambda self: None)
    load_fonts()
    config = Config(home=tmp_path / "profile", project_root=tmp_path / "projects")
    windows = []

    def prepare_close(window):
        if window.closing:
            return
        worker = window.worker
        if worker is not None and hasattr(worker, "task"):
            worker.task.cancel.stop()
            qtbot.waitUntil(lambda: not worker.isRunning(), timeout=5000)
            qtbot.wait(10)
        window.worker = None
        window._phone_rebinding = False
        window._restart_requested = False
        window._restart_command = None
        window.save_current_draft = lambda: True
        window.save_sites_drafts = lambda: True
        window.retry_unsaved_response = lambda: True
        window.force_quit = True

    def create():
        window = Window(config)
        qtbot.addWidget(window, before_close_func=prepare_close)
        windows.append(window)
        window.show()
        qtbot.wait(10)
        return window

    yield create
    for window in windows:
        if window.closing:
            continue
        prepare_close(window)
        window.close()


def saved_conversation(window, title="Characterized chat"):
    identifier = window.store.conversation(title)
    window.store.message(identifier, "user", "A stored question")
    window.store.message(identifier, "assistant", "A stored answer")
    window.refresh_history()
    window.open_conversation(window.history.item(0))
    return identifier


def pending_update():
    running = ReleaseIdentity("1.4.3", "1111111111111111", Path("C:/inert/old/naadan.ai.exe"))
    installed = ReleaseIdentity("1.4.4", "2222222222222222", Path("C:/inert/new/naadan.ai.exe"))
    return ActivationStatus(running, installed, "restart_required", "Update installed — restart to finish")


@pytest.mark.parametrize(
    "index,title,page,mode",
    [(0, "Chat", 0, "Chat"), (1, "Work", 0, "Work · Plan & draft"), (7, "Sites", 7, "Chat")],
)
def test_navigation_keeps_separate_drafts_and_contextual_controls(
    characterized_window, index, title, page, mode
):
    window = characterized_window()
    window.composer.setPlainText("Unsent chat question")
    window.sites_page.prompt.setPlainText("Unsent website request")
    window.nav.setCurrentRow(index)
    assert window.page_title.text() == title
    assert window.pages.currentIndex() == page
    assert window.mode.currentText() == mode
    assert window.composer.toPlainText() == "Unsent chat question"
    assert window.sites_page.prompt.toPlainText() == "Unsent website request"
    assert window.sidebar_stack.currentIndex() == (1 if index == 7 else 0)
    assert window.conversation_title.isVisible() is (index < 2)


def test_draft_only_actions_do_not_replace_or_send_existing_text(characterized_window, qtbot):
    window = characterized_window()
    window.composer.setPlainText("Keep this exact unsent text")
    window.study_followup("A possible next question")
    qtbot.mouseClick(window.suggestion_buttons[0], Qt.MouseButton.LeftButton)
    assert window.composer.toPlainText() == "Keep this exact unsent text"
    assert window.worker is None
    assert window.conversation_id is None
    window.composer.clear()
    window.study_followup("A possible next question")
    assert window.composer.toPlainText() == "A possible next question"
    assert window.worker is None


def test_chat_and_work_draft_mode_survive_reopening(characterized_window):
    window = characterized_window()
    window.composer.setPlainText("Draft waiting for tomorrow")
    window.mode.setCurrentText("Work · Plan & draft")
    assert window.save_current_draft()
    window.close()
    reopened = characterized_window()
    assert reopened.composer.toPlainText() == "Draft waiting for tomorrow"
    assert reopened.mode.currentText() == "Work · Plan & draft"
    assert reopened.worker is None


def test_delete_button_cancellation_then_confirmation_removes_only_selected_chat(
    characterized_window, monkeypatch, qtbot
):
    window = characterized_window()
    retained = window.store.conversation("Keep this other chat")
    window.store.message(retained, "user", "Independent conversation")
    selected = saved_conversation(window)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    qtbot.mouseClick(window.delete_chat_button, Qt.MouseButton.LeftButton)
    assert window.store.messages(selected)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    qtbot.mouseClick(window.delete_chat_button, Qt.MouseButton.LeftButton)
    assert not window.store.messages(selected)
    assert window.store.messages(retained)[0]["content"] == "Independent conversation"
    assert window.conversation_id is None
    assert window.conversation_stack.currentWidget() is window.empty_state


def test_settings_replace_all_local_clients_and_ignore_old_async_results(characterized_window):
    window = characterized_window()
    old_api, old_health = window.api, window.health
    window.endpoint.setText("http://127.0.0.1:11436")
    window.coder.setCurrentText("characterized-coder")
    window.context.setValue(8192)
    window.save_settings()
    assert window.api is not old_api
    assert window.workflow.api is window.api
    assert window.mobile.api is window.api
    assert window.store.setting("ollama_url") == "http://127.0.0.1:11436"
    assert window.store.setting("coder") == "characterized-coder"
    assert window.store.setting("context") == 8192
    current_status = window.model_status.text()
    window.apply_models_result(old_api, ["obsolete-model"], "Obsolete model result")
    window.apply_health_result(old_health, True, "Obsolete health result")
    assert window._model_names == []
    assert window.model_status.text() == current_status


def test_maintenance_signal_and_theme_selection_remain_wired(characterized_window):
    window = characterized_window()
    window.signals.maintenance.emit("Controlled maintenance notice")
    assert window.statusBar().currentMessage() == "Controlled maintenance notice"
    window.nav.setCurrentRow(6)
    window.theme_select.setCurrentText("light")
    assert window.store.setting("theme") == "light"
    window.close()
    reopened = characterized_window()
    assert reopened.theme_select.currentText() == "light"
    assert not reopened.integrations.enabled["github"]
    assert not reopened.integrations.enabled["supabase"]


def test_worker_stop_keeps_partial_response_and_restores_controls(characterized_window, monkeypatch, qtbot):
    window = characterized_window()
    entered = Event()

    def stream(_model, _messages, cancel, *_args):
        entered.set()
        yield {"message": {"content": "A retained partial response"}}
        while not cancel.event.wait(0.01):
            pass
        cancel.check()

    monkeypatch.setattr(window.api, "stream", stream)
    window.composer.setPlainText("Hello")
    window.send()
    qtbot.waitUntil(entered.is_set)
    qtbot.waitUntil(lambda: bool(window.pending_tokens or window.partial))
    window.nav.setCurrentRow(1)
    assert window.mode.currentText() == "Chat"
    qtbot.mouseClick(window.stop, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(window.send_button.isEnabled, timeout=5000)
    response = window.store.messages(window.conversation_id)[-1]
    assert response["status"] == "stopped"
    assert "A retained partial response" in response["content"]
    assert window.task_state == State.STOPPED
    assert not window.stop.isEnabled()


def test_saved_work_progress_and_result_reappear_when_history_opens(characterized_window):
    window = characterized_window()
    identifier = saved_conversation(window)
    result = window.config.project_root / "work" / "characterized" / "result.md"
    result.parent.mkdir(parents=True)
    result.write_text("A saved local result", encoding="utf-8")
    window._active_work = True
    window._work_message_id = window.store.rows(
        "SELECT id FROM messages WHERE conversation_id=? ORDER BY id DESC", (identifier,)
    )[0]["id"]
    steps = [{"title": "Save the result", "state": "finished"}]
    window.on_event({"kind": "work_plan", "state": "working", "text": json.dumps(steps)})
    window.on_event({"kind": "file", "state": "working", "text": str(result)})
    window.save_work_progress("finished")
    window.new_chat()
    window.refresh_history()
    window.open_conversation(window.history.item(0))
    assert window._work_result_path == result
    assert window.work_card.open_button.isEnabled()
    assert window.work_card._steps == steps
    assert window.store.setting(f"work_result:{identifier}") == "work/characterized/result.md"


def test_recovered_site_request_uses_clipboard_when_unsent_edits_exist(characterized_window, monkeypatch):
    window = characterized_window()
    monkeypatch.setattr(window.mobile.sites, "recover_request", lambda _: "Entire recovered request")
    window.sites_page.prompt.setPlainText("Keep my unsent changes")
    window.recover_site_request("inert-site")
    assert window.sites_page.prompt.toPlainText() == "Keep my unsent changes"
    assert QApplication.clipboard().text() == "Entire recovered request"
    assert window.worker is None


def test_queued_restart_cancellation_keeps_active_work_running(characterized_window):
    window = characterized_window()
    worker = SimpleNamespace(isRunning=lambda: True)
    window.worker = worker
    window.apply_activation_status(pending_update())
    assert window.restart_button.text() == "Restart after task"
    window.restart_button.click()
    assert window._restart_requested
    assert window.restart_button.text() == "Cancel restart"
    window.restart_button.click()
    assert not window._restart_requested
    assert window.worker is worker
    assert not window.closing


@pytest.mark.parametrize("guard", ["save_current_draft", "save_sites_drafts", "retry_unsaved_response"])
def test_unsaved_close_guard_preserves_open_store(characterized_window, monkeypatch, guard):
    window = characterized_window()
    monkeypatch.setattr(window, guard, lambda: False)
    window.force_quit = True
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    assert not window.closing
    assert window.store.rows("SELECT count(*) AS count FROM conversations")[0]["count"] == 0


def test_failed_response_checkpoint_retains_visible_text_until_retry(characterized_window, monkeypatch):
    window = characterized_window()
    identifier = saved_conversation(window)
    window.live_response_id = window.store.begin_response(identifier)
    checkpoint = window.store.checkpoint_response

    def disk_full(*_args):
        raise sqlite3.OperationalError("Controlled fixture storage failure")

    monkeypatch.setattr(window.store, "checkpoint_response", disk_full)
    assert not window.persist_response("Unsaved partial answer")
    assert window._unsaved_response == (window.live_response_id, "Unsaved partial answer", None)
    assert window.task_status.text() == "Not saved"
    monkeypatch.setattr(window.store, "checkpoint_response", checkpoint)
    assert window.retry_unsaved_response()
    assert window._unsaved_response is None
    assert window.store.messages(identifier)[-1]["content"] == "Unsaved partial answer"
