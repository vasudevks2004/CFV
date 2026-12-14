"""Daily-use failures at GUI, persistence and background-service boundaries."""

import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

import local_foundry.app as app_module
from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.ollama import Ollama
from local_foundry.theme import load_fonts


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    monkeypatch.setattr(Window, "poll_telemetry", lambda self: None)
    load_fonts()
    current = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"))
    qtbot.addWidget(current)
    qtbot.wait(2)
    yield current
    current.force_quit = True
    current.close()


def test_draft_restores_original_chat_even_when_outside_recent_history(window):
    original = window.store.conversation("Older chat with an unsent draft")
    window.store.message(original, "assistant", "The saved context for this old chat")
    for index in range(205):
        window.store.conversation(f"Newer chat {index}")
    window.store.save_draft("desktop", "Continue this older discussion", original, "Chat")
    window.refresh_history()
    assert all(
        window.history.item(index).data(app_module.Qt.ItemDataRole.UserRole) != original
        for index in range(window.history.count())
    )
    window.restore_current_draft()
    assert window.conversation_id == original
    assert window.composer.toPlainText() == "Continue this older discussion"
    assert window.conversation_title.text() == "Older chat with an unsent draft"


def test_late_health_result_cannot_replace_new_endpoint_status(window, qtbot):
    started, release, finished = Event(), Event(), Event()

    def blocked_check():
        started.set()
        release.wait(3)
        finished.set()
        return True, "OLD endpoint ready"

    window.health = SimpleNamespace(check=blocked_check)
    window.check_health()
    assert started.wait(1)
    window.health = SimpleNamespace(check=lambda: (False, "NEW endpoint unavailable"))
    window.show_health(False, "NEW endpoint unavailable")
    release.set()
    qtbot.waitUntil(finished.is_set, timeout=4000)
    qtbot.wait(80)
    assert not window._health_ready
    assert "OLD endpoint" not in window.model_status.text()


def test_late_model_list_cannot_replace_new_endpoint_models(window, qtbot, monkeypatch):
    started, release, finished = Event(), Event(), Event()
    previous = window.api

    def blocked_get(path):
        if path == "/api/tags":
            started.set()
            release.wait(3)
            return {"models": [{"name": "old:model"}]}
        finished.set()
        return {"version": "old-review-version"}

    monkeypatch.setattr(previous, "get", blocked_get)
    Window.refresh_models.__wrapped__ if hasattr(Window.refresh_models, "__wrapped__") else None
    # The fixture suppresses only the scheduled startup refresh. Invoke the
    # original implementation saved below so this test owns the worker.
    ORIGINAL_REFRESH_MODELS(window)
    assert started.wait(1)
    window.api = Ollama("http://127.0.0.1:12346")
    window._model_names = ["new:model"]
    release.set()
    qtbot.waitUntil(finished.is_set, timeout=4000)
    qtbot.wait(80)
    assert window._model_names == ["new:model"]
    previous.client.close()


ORIGINAL_REFRESH_MODELS = Window.refresh_models


def test_phone_timers_never_reopen_listener_during_restore(window, qtbot, monkeypatch):
    calls = []
    window.store.set_setting("phone_connection", {"host": "127.0.0.1", "port": 18768})
    monkeypatch.setattr(window.mobile, "start", lambda *args: calls.append(("start", args)))
    monkeypatch.setattr(window.mobile, "rebind", lambda *args: calls.append(("rebind", args)))
    monkeypatch.setattr(app_module, "preferred_address", lambda *args: "192.168.1.3")
    window.signals.phone_rebound.disconnect()
    window.signals.phone_rebound.connect(lambda error: None)
    window._restore_in_progress = True
    window.restore_phone_access()
    window.check_phone_network()
    window.mobile.info = SimpleNamespace(url="https://192.168.1.2:8765")
    window.check_phone_network()
    qtbot.wait(80)
    assert calls == []
    window.mobile.info = None
    window._restore_in_progress = False


def test_automatic_backup_does_not_confuse_local_day_with_utc(window, qtbot, monkeypatch):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 11, 29, 18, 45, tzinfo=UTC)
            return value if tz is not None else value.replace(tzinfo=None)

    monkeypatch.setattr(app_module, "datetime", FixedDateTime, raising=False)
    monkeypatch.setattr(
        app_module, "time", SimpleNamespace(strftime=lambda *args: "2026-11-30", monotonic=time.monotonic)
    )
    window.store.set_setting("last_backup_day", "2026-11-30")
    saved = Event()
    monkeypatch.setattr(window.store, "auto_backup", lambda: (saved.set(), Path("review-backup.sqlite3"))[1])
    window.automatic_backup()
    qtbot.waitUntil(saved.is_set, timeout=2000)


def test_response_checkpoint_disk_failure_retains_visible_output(window, monkeypatch):
    conversation = window.store.conversation("A reply during low storage")
    window.conversation_id = conversation
    window.live_response_id = window.store.begin_response(conversation)
    window.active_message = window.add_message("assistant", "Already shown ")
    window.partial = "Already shown "
    window.pending_tokens = "new output"

    def full_disk(*args, **kwargs):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(window.store, "checkpoint_response", full_disk)
    window.flush_tokens()
    assert window.partial == "Already shown new output"
    assert window.live_response_id is not None
    assert window._unsaved_response
    status = " ".join(
        [window.model_status.text(), window.task_status.text(), window.statusBar().currentMessage()]
    )
    assert "not saved" in status.lower()


def test_chat_visual_is_delivered_and_persisted_by_the_normal_send_pipeline(window, qtbot, monkeypatch):
    from local_foundry.chat_widgets import ChatMessage
    from local_foundry.lesson_visuals import has_visual

    calls = []

    def stream(*args):
        calls.append(args)
        yield {"message": {"content": "A simple comparison."}}

    monkeypatch.setattr(window.api, "stream", stream)
    window.composer.setPlainText("Explain Django render() vs redirect().")
    window.send()
    qtbot.waitUntil(
        lambda: (
            bool(window.store.messages(window.conversation_id))
            and window.store.messages(window.conversation_id)[-1]["status"] == "finished"
        ),
        timeout=6000,
    )
    saved = window.store.messages(window.conversation_id)[-1]
    assert saved["role"] == "assistant" and has_visual(saved["content"])
    assert any(message.text == saved["content"] for message in window.findChildren(ChatMessage))
    assert len(calls) == 1
    qtbot.waitUntil(lambda: not window.is_busy(), timeout=6000)
