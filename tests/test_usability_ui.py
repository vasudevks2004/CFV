"""Preferences and Work through actual native desktop controls and persistence."""

from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QDialog

import local_foundry.app as app_module
from local_foundry.answer_preferences import get_preferences
from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.lesson_visual_widgets import LessonVisual
from local_foundry.preferences_ui import AnswerPreferencesDialog
from local_foundry.theme import load_fonts
from tests.test_work_tasks import DraftAPI


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    monkeypatch.setattr(Window, "poll_telemetry", lambda self: None)
    load_fonts()
    value = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"))
    qtbot.addWidget(value)
    value.show()
    yield value
    if value.worker and value.worker.isRunning():
        value.stop_task()
        qtbot.waitUntil(lambda: not value.worker.isRunning(), timeout=8000)
    value.force_quit = True
    value.close()


def wait_answer(window, qtbot):
    qtbot.waitUntil(lambda: window.live_response_id is None and not window.worker.isRunning(), timeout=8000)
    qtbot.wait(25)


def test_framing_choices_prepare_drafts_and_resolve_original_question_once(window, qtbot, monkeypatch):
    calls = []

    def stream(model, messages, *args):
        calls.append(messages)
        yield {"message": {"content": "Django helps build web applications."}}

    monkeypatch.setattr(window.api, "stream", stream)
    window.composer.setPlainText("Teach me Django.")
    window.send()
    wait_answer(window, qtbot)
    assert not calls and window.preference_question.isVisible()
    assert get_preferences(window.store, window.conversation_id)["state"] == "asked"
    window.preference_question.chosen.emit("Quick answer")
    assert window.composer.toPlainText() == "Quick answer" and not calls
    window.send()
    wait_answer(window, qtbot)
    assert len(calls) == 1
    assert any("Teach me Django." in message["content"] for message in calls[0] if message["role"] == "user")
    assert get_preferences(window.store, window.conversation_id)["profile"]["style"] == "concise"
    assert not window.preference_question.isVisible()
    window.composer.setPlainText("Teach me another topic.")
    window.send()
    wait_answer(window, qtbot)
    assert len(calls) == 2 and not window.preference_question.isVisible()


def test_editor_adopts_new_chat_without_overwriting_draft_or_global_default(window, monkeypatch):
    initial = get_preferences(window.store)["profile"]
    window.composer.setPlainText("An unsent question")

    def choose(dialog):
        dialog.style_choice.setCurrentIndex(dialog.style_choice.findData("concise"))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AnswerPreferencesDialog, "exec", choose)
    window.edit_answer_preferences()
    assert window.conversation_id is not None
    assert window.composer.toPlainText() == "An unsent question"
    assert get_preferences(window.store, window.conversation_id)["profile"]["style"] == "concise"
    assert get_preferences(window.store)["profile"] == initial
    assert window.store.load_draft("desktop")["text"] == "An unsent question"
    window.preference_question.chosen.emit("Detailed lesson with visuals and practice")
    window.use_suggestion("Another starter", "Chat")
    assert window.composer.toPlainText() == "An unsent question"


def test_basic_settings_and_work_entry_are_clear_and_advanced_tools_remain_available(window):
    window.nav.setCurrentRow(6)
    assert window.theme_select.isVisible()
    assert not window.endpoint.isVisible() and not window.context.isVisible()
    window.advanced_settings_toggle.click()
    assert window.endpoint.isVisible() and window.context.isVisible()
    window.nav.setCurrentRow(1)
    assert window.pages.currentIndex() == 0
    assert window.mode.currentText() == "Work · Plan & draft"
    assert window.work_card.isVisible()
    window.show_workspace()
    assert window.pages.currentIndex() == 1
    window.nav.itemClicked.emit(window.nav.item(1))
    assert window.pages.currentIndex() == 0


def test_work_result_button_opens_actual_saved_artifact_and_restores_from_history(window, qtbot, monkeypatch):
    api = DraftAPI()
    monkeypatch.setattr(window.api, "stream", api.stream)
    monkeypatch.setattr(window.api, "structured", api.structured)
    window.mode.setCurrentText("Work · Plan & draft")
    window.composer.setPlainText("Write a short proposal.")
    window.send()
    wait_answer(window, qtbot)
    cid = window.conversation_id
    path = window._work_result_path
    assert path and path.is_file()
    assert window.work_card.open_button.isEnabled()
    assert window.store.setting(f"work_result_message:{cid}")
    assert all(step["state"] == "finished" for step in window.work_card._steps)
    opened = []
    monkeypatch.setattr(
        app_module.QDesktopServices, "openUrl", lambda url: opened.append(QUrl(url).toLocalFile())
    )
    window.work_card.open_button.click()
    assert len(opened) == 1 and Path(opened[0]) == path
    window.new_chat()
    assert not window.work_card.open_button.isEnabled()
    item = next(
        window.history.item(index)
        for index in range(window.history.count())
        if window.history.item(index).data(app_module.Qt.ItemDataRole.UserRole) == cid
    )
    window.open_conversation(item)
    assert window._work_result_path == path and window.work_card.open_button.isEnabled()


def test_failed_work_shows_failed_step_and_retry_protects_a_new_draft(window, qtbot, monkeypatch):
    api = DraftAPI()
    monkeypatch.setattr(window.api, "structured", api.structured)

    def failure(*args):
        raise RuntimeError("The local model stopped during the draft")

    monkeypatch.setattr(window.api, "stream", failure)
    window.mode.setCurrentText("Work · Plan & draft")
    window.composer.setPlainText("Draft a plan.")
    window.send()
    wait_answer(window, qtbot)
    assert "failed" in window.work_card.summary.text().lower()
    assert any(step["state"] == "failed" for step in window.work_card._steps)
    assert not window.work_card.open_button.isEnabled()
    assert window.retry_button.isVisible()
    window.composer.setPlainText("A different unsent question")
    serial = window._job_serial
    window.retry_button.click()
    assert window.composer.toPlainText() == "A different unsent question"
    assert window._job_serial == serial


def test_long_diagram_collapses_and_expands_without_losing_steps(qtbot):
    spec = {
        "version": 1,
        "title": "Long explanation",
        "flows": [
            {
                "title": f"Flow {number}",
                "steps": ["First", "Middle", "Last"],
                "note": "Every step remains available.",
            }
            for number in range(3)
        ],
    }
    visual = LessonVisual(spec)
    qtbot.addWidget(visual)
    visual.resize(440, 300)
    visual.show()
    visual.adjustSize()
    assert not visual.expanded
    collapsed = visual.minimumHeight()
    visual.expand_button.click()
    visual.adjustSize()
    qtbot.waitUntil(lambda: visual.minimumHeight() > collapsed)
    assert all(panel.isVisible() for panel, *_ in visual.panels)
    assert sum(len(strip.nodes) for strip in visual.strips) == 9
    visual.expand_button.click()
    visual.adjustSize()
    assert not visual.expanded and visual.minimumHeight() == collapsed
