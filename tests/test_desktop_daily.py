"""Native Qt lifecycle and actual crash checkpoints; no live inference."""

import base64
import json
import sqlite3
import ssl
import subprocess
import sys
import time
from pathlib import Path
from threading import Event
from uuid import uuid4

import httpx
import pytest
from PySide6.QtWidgets import QApplication

from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.desktop_lifecycle import SingleInstance
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.storage import Store
from local_foundry.theme import load_fonts


@pytest.fixture
def make_window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    monkeypatch.setattr(Window, "poll_telemetry", lambda self: None)
    monkeypatch.setattr(Window, "check_health", lambda self: None)
    monkeypatch.setattr(Window, "automatic_backup", lambda self: None)
    monkeypatch.setattr(QApplication, "quit", lambda *args: None)
    load_fonts()
    windows = []
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")

    def create(background=False):
        window = Window(config, background=background)
        qtbot.addWidget(window)
        windows.append(window)
        qtbot.wait(1)
        return window

    yield create
    for window in windows:
        if not window.closing:
            window.force_quit = True
            window.close()


def test_background_window_close_keeps_phone_service_and_explicit_quit_stops_it(make_window, monkeypatch):
    class Tray:
        def showMessage(self, *args):
            pass

        def hide(self):
            pass

    monkeypatch.setattr(Window, "install_tray", lambda self: setattr(self, "tray", Tray()))
    window = make_window(background=True)
    window.mobile.start("127.0.0.1", 0)
    window.show()
    window.close()
    assert not window.isVisible()
    assert window.mobile.running
    assert not window.closing
    window.quit_application()
    assert window.closing
    assert not window.mobile.running


def test_single_instance_never_steals_live_owner(qtbot, tmp_path):
    owner = SingleInstance(tmp_path)
    second = SingleInstance(tmp_path)
    third = SingleInstance(tmp_path)
    shown = []
    owner.show_requested.connect(lambda: shown.append(True))
    try:
        assert owner.acquire()
        assert not second.acquire()
        qtbot.waitUntil(lambda: bool(shown))
        assert owner.server.isListening()
        assert not third.acquire()
        assert owner.server.isListening()
    finally:
        owner.server.close()
        second.server.close()
        third.server.close()


def test_unsent_draft_and_mode_survive_a_fresh_window(make_window, qtbot):
    original = make_window()
    original.mode.setCurrentText("Work · Plan & draft")
    original.composer.setPlainText("A draft that must survive closing the app")
    qtbot.waitUntil(lambda: bool(original.store.load_draft("desktop")))
    original.close()
    reopened = make_window()
    assert reopened.composer.toPlainText() == "A draft that must survive closing the app"
    assert reopened.mode.currentText() == "Work · Plan & draft"


def test_crash_checkpoint_is_visible_after_restart_without_reexecuting(make_window, tmp_path):
    code = """
from pathlib import Path
import os, sys
from local_foundry.storage import Store
home=Path(sys.argv[1]); store=Store(home/'foundry.sqlite3')
conversation=store.conversation('Interrupted fixture response')
store.message(conversation,'user','A request accepted before the crash')
response=store.begin_response(conversation)
store.checkpoint_response(response,'A durable partial fixture response')
os._exit(23)
"""
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code, str(tmp_path / "data")],
        check=False,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 23
    reopened = make_window()
    conversation = reopened.store.rows("SELECT id FROM conversations")[0]["id"]
    messages = reopened.store.messages(conversation)
    assert len(messages) == 2
    assert messages[-1]["content"] == "A durable partial fixture response"
    assert messages[-1]["status"] == "stopped"
    reopened.open_conversation(reopened.history.item(0))
    assert reopened.conversation_id == conversation
    assert reopened.live_response_id is None


def test_unavailable_model_does_not_block_saved_history(make_window):
    window = make_window()
    conversation = window.store.conversation("Available while model is down")
    window.store.message(conversation, "assistant", "A saved fixture answer")
    window.refresh_history()
    window.show_health(False, "Local AI unavailable · history and drafts are still available")
    window.open_conversation(window.history.item(0))
    assert window.conversation_id == conversation
    assert window.store.messages(conversation)[0]["content"] == "A saved fixture answer"
    assert "unavailable" in window.model_status.text()


def test_failed_acceptance_keeps_unsent_prompt(make_window, monkeypatch):
    window = make_window()
    prompt = "Keep this text if the database cannot accept it"
    window.composer.setPlainText(prompt)
    window.save_current_draft()

    def full_disk(*args, **kwargs):
        raise sqlite3.OperationalError("database or disk is full")

    previous = window.conversation_id
    monkeypatch.setattr(window.store, "accept_desktop", full_disk)
    window.send()
    assert window.composer.toPlainText() == prompt
    assert window.conversation_id == previous
    assert window.store.rows("SELECT * FROM conversations") == []
    assert window.worker is None or not window.worker.isRunning()


def test_each_conversation_retains_its_own_draft_and_mode(make_window):
    window = make_window()
    first = window.store.conversation("First draft fixture")
    second = window.store.conversation("Second draft fixture")
    window.refresh_history()

    def open_saved(conversation):
        for index in range(window.history.count()):
            item = window.history.item(index)
            if item.data(256) == conversation:
                window.open_conversation(item)
                return
        raise AssertionError("Saved fixture conversation is missing")

    window.composer.setPlainText("Independent new-chat draft")
    window.mode.setCurrentText("Chat")
    open_saved(first)
    assert window.composer.toPlainText() == ""
    window.composer.setPlainText("Draft for the first conversation")
    window.mode.setCurrentText("Work · Plan & draft")
    open_saved(second)
    assert window.composer.toPlainText() == ""
    window.composer.setPlainText("Draft for the second conversation")
    window.mode.setCurrentText("Chat")
    open_saved(first)
    assert window.composer.toPlainText() == "Draft for the first conversation"
    assert window.mode.currentText() == "Work · Plan & draft"
    window.new_chat()
    assert window.composer.toPlainText() == "Independent new-chat draft"
    assert window.mode.currentText() == "Chat"
    open_saved(second)
    assert window.composer.toPlainText() == "Draft for the second conversation"
    assert window.mode.currentText() == "Chat"


def test_desktop_acceptance_rolls_back_all_messages_if_placeholder_cannot_be_saved(tmp_path):
    store = Store(tmp_path / "recovery.sqlite3")
    try:
        store.save_draft("desktop", "Keep this draft during failed acceptance")
        store.db.executescript("""
CREATE TRIGGER simulate_failed_response BEFORE INSERT ON messages
WHEN new.role='assistant' BEGIN SELECT RAISE(ABORT, 'Fixture storage failure'); END;
""")
        with pytest.raises(sqlite3.Error, match="Fixture storage failure"):
            store.accept_desktop(None, "A prompt that must not be half accepted")
        assert store.rows("SELECT * FROM conversations") == []
        assert store.rows("SELECT * FROM messages") == []
        assert store.load_draft("desktop")["text"] == "Keep this draft during failed acceptance"
    finally:
        store.close()


def test_live_phone_task_survives_rebind_without_replaying_request(tmp_path):
    class BlockingFixtureModel:
        def __init__(self):
            self.started, self.release = Event(), Event()
            self.calls = 0

        def stream(self, model, messages, cancel, context):
            self.calls += 1
            yield {"message": {"content": "Partial fixture response. "}}
            self.started.set()
            while not self.release.wait(0.01):
                cancel.check()
            yield {"message": {"content": "Finished after changing address."}}

    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "foundry.sqlite3")
    model = BlockingFixtureModel()
    bridge = MobileBridge(model, store, config)
    original = bridge.start("127.0.0.1", 0)
    payload = json.loads(base64.urlsafe_b64decode(original.pairing_code.split(":", 1)[1] + "=="))
    context = ssl.create_default_context(cafile=str(config.home / "mobile/cert.pem"))
    context.check_hostname = False  # Test trusts the exact fixture leaf across its two loopback addresses.
    headers = {"Authorization": "Bearer " + payload["token"]}
    body = {"prompt": "Continue this fixture during a network change", "request_id": str(uuid4())}
    try:
        with httpx.Client(
            base_url=original.url, verify=context, headers=headers, trust_env=False, timeout=8
        ) as client:
            job = client.post("/v1/chat", json=body).json()
            assert model.started.wait(3)
        moved = bridge.rebind("127.0.0.2")
        assert moved.fingerprint == original.fingerprint
        assert moved.url != original.url
        with httpx.Client(
            base_url=moved.url, verify=context, headers=headers, trust_env=False, timeout=8
        ) as client:
            retried = client.post("/v1/chat", json=body)
            assert retried.status_code == 200
            assert retried.json()["id"] == job["id"]
            assert retried.json()["state"] == "working"
            model.release.set()
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                result = client.get("/v1/jobs/" + job["id"]).json()
                if result["state"] == "finished":
                    break
                time.sleep(0.02)
            assert result["state"] == "finished"
            assert result["text"] == "Partial fixture response. Finished after changing address."
            assert model.calls == 1
            assert len(store.messages(result["conversation_id"])) == 2
    finally:
        model.release.set()
        bridge.close()
        store.close()
