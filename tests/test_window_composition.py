"""Exercise composed ownership, queued callbacks and safe UI entry failures."""

import json
from threading import Thread, get_ident

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QStatusBar

from local_foundry.diagnostics import safe_ui_failure
from local_foundry.ui.bindings import ActionDispatcher
from local_foundry.ui.signal_relay import JobRelay
from local_foundry.ui.views.chat import ChatPage

pytest_plugins = ("tests.test_window_characterization",)


def test_legacy_widget_alias_refers_to_the_owned_chat_view(characterized_window):
    window = characterized_window()
    owner, name = window._bindings.fields["composer"]
    assert isinstance(owner, ChatPage)
    assert name == "composer" and window.composer is owner.composer
    window.composer.setPlainText("A retained draft")
    assert owner.composer.toPlainText() == "A retained draft"


def test_worker_origin_signals_are_received_on_the_gui_thread(characterized_window, monkeypatch, qtbot):
    window = characterized_window()
    calls = []
    gui_thread = get_ident()
    monkeypatch.setattr(window, "network_status", lambda value: calls.append((value, get_ident())))
    thread = Thread(target=lambda: window.signals.network.emit("Fixture status"))
    thread.start()
    thread.join(timeout=2)
    qtbot.waitUntil(lambda: bool(calls))
    assert calls == [("Fixture status", gui_thread)]


def test_unexpected_user_intent_never_formats_exception_or_chat_text(qtbot, caplog):
    class PrivateFailure(Exception):
        def __str__(self):
            raise AssertionError("Exception contents must not be read")

    class FakeWindow:
        def __init__(self):
            self.status = QStatusBar()
            qtbot.addWidget(self.status)

        def fail(self):
            raise PrivateFailure("private-chat-token-fixture")

        def statusBar(self):
            return self.status

    window = FakeWindow()
    ActionDispatcher(window).dispatch("fail")
    assert window.status.currentMessage() == safe_ui_failure()
    assert "PrivateFailure" in caplog.text
    assert "private-chat-token-fixture" not in caplog.text


def test_restart_recipes_keeps_controller_bound_to_active_scheduler(characterized_window):
    window = characterized_window()
    original = window.recipes
    window.restart_recipes()
    assert window.recipes is not original
    assert window.recipes_controller.recipes is window.recipes
    window.recipe_name.setText("Fresh scheduler")
    window.recipe_editor.setPlainText(json.dumps([{"action": "chat", "prompt": "Fixture task"}]))
    window.recipe_minutes.setValue(1)
    window.save_recipe()
    assert len(window.recipes.scheduler.get_jobs()) == 1


def test_completed_jobs_release_their_qobject_relays(characterized_window, qtbot):
    window = characterized_window()
    for _ in range(3):
        assert window.start_job(lambda task: "Fixture result")
        qtbot.waitUntil(lambda: not window.worker.isRunning())
        qtbot.waitUntil(window.send_button.isEnabled)
        qtbot.waitUntil(lambda: not window.findChildren(JobRelay))


def test_unknown_close_failure_keeps_window_open_and_logs_only_metadata(
    characterized_window, monkeypatch, caplog
):
    window = characterized_window()

    class UnexpectedClose(Exception):
        def __str__(self):
            raise AssertionError("Exception contents must not be read")

    def fail():
        raise UnexpectedClose("private-close-fixture")

    with monkeypatch.context() as patch:
        patch.setattr(window.mobile, "close", fail)
        event = QCloseEvent()
        window.closeEvent(event)
        assert not event.isAccepted() and not window.closing
        assert window.statusBar().currentMessage() == safe_ui_failure()
    assert "UnexpectedClose" in caplog.text and "private-close-fixture" not in caplog.text


def test_startup_control_flow_and_unknown_failure_keep_exit_contract(monkeypatch, caplog):
    import local_foundry.app as application
    from local_foundry.data_recovery import RecoveryCancelled
    from local_foundry.desktop_lifecycle import ActivationUnconfirmed

    notices = []
    monkeypatch.setattr(application, "_notice", notices.append)

    def raise_error(error):
        def fail():
            raise error

        return fail

    for error in (RecoveryCancelled(), ActivationUnconfirmed("Fixture status")):
        monkeypatch.setattr(application, "_run_app", raise_error(error))
        with pytest.raises(type(error)):
            application.main()
    assert notices == []
    monkeypatch.setattr(application, "_run_app", raise_error(Exception("private-startup-fixture")))
    with pytest.raises(SystemExit) as stopped:
        application.main()
    assert stopped.value.code == 1 and notices == [safe_ui_failure()]
    assert "private-startup-fixture" not in caplog.text
