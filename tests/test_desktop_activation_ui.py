"""Real desktop restart controls with inert release identities and no live launch."""

import os
import sqlite3
from pathlib import Path
from threading import Event, get_ident
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QCloseEvent

import local_foundry.app as app_module
import local_foundry.update_activation as activation_module
from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.theme import load_fonts
from local_foundry.update_activation import ActivationStatus, ReleaseIdentity


class FakeMonitor:
    def __init__(self):
        self.running = ReleaseIdentity("1.4.0", "1111111111111111", Path("C:/inert/old/naadan.ai.exe"))
        installed = ReleaseIdentity("1.4.1", "2222222222222222", Path("C:/inert/new/naadan.ai.exe"))
        self.status = ActivationStatus(
            self.running, installed, "restart_required", "Update installed — restart to finish"
        )
        self.scans = []
        self.preparations = []
        self.preparing = Event()
        self.release = Event()
        self.release.set()
        self.error = ""

    def running_identity(self):
        return self.running

    def scan(self):
        self.scans.append(get_ident())
        return self.status

    def prepare_restart_command(self, status, pid):
        self.preparations.append((status, pid, get_ident()))
        self.preparing.set()
        assert self.release.wait(5), "The controlled preparation was not released."
        if self.error:
            raise ValueError(self.error)
        return [str(status.installed.executable), "--wait-for-exit", str(pid)]


@pytest.fixture
def desktop(qtbot, tmp_path, monkeypatch):
    fake = FakeMonitor()
    monkeypatch.setattr(activation_module, "UpdateActivationMonitor", lambda: fake)
    for name in ("refresh_models", "poll_telemetry", "check_health", "restore_phone_access"):
        monkeypatch.setattr(Window, name, lambda self: None)
    load_fonts()
    window = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"), background=False)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(5)
    yield window, fake
    fake.release.set()
    if not window.closing:
        window._restart_requested = False
        window._restart_command = None
        window.worker = None
        window._phone_rebinding = False
        window._unsaved_response = None
        window.save_current_draft = lambda: True
        window.save_sites_drafts = lambda: True
        window.retry_unsaved_response = lambda: True
        window.force_quit = True
        window.close()


def test_settings_identifies_running_process_and_update_banner(desktop):
    window, fake = desktop
    assert window.running_version.text() == "Running version: " + fake.running.label
    assert window.update_banner.isHidden()
    window.apply_activation_status(fake.status)
    assert not window.update_banner.isHidden()
    assert window.update_message.text() == "Update installed — restart to finish"
    assert window.installed_version.text() == "Installed version: " + fake.status.installed.label
    assert window.restart_button.text() == "Restart now"
    current = ActivationStatus(
        fake.running, fake.running, "current", "You are running the installed version."
    )
    window.apply_activation_status(current)
    assert window.update_banner.isHidden()


def test_scan_runs_off_gui_thread_and_applies_queued_result(desktop, qtbot):
    window, fake = desktop
    window.check_installed_update()
    qtbot.waitUntil(lambda: window._activation_status is fake.status)
    assert fake.scans and fake.scans[0] != get_ident()
    assert not window._activation_busy
    assert not window.update_banner.isHidden()


def test_restart_after_task_queues_without_canceling_current_work(desktop, monkeypatch):
    window, fake = desktop
    window.worker = SimpleNamespace(isRunning=lambda: True)
    stopped = []
    monkeypatch.setattr(window, "stop_task", lambda: stopped.append(True))
    window.apply_activation_status(fake.status)
    assert window.restart_button.text() == "Restart after task"
    window.restart_button.click()
    assert window._restart_requested
    assert window.restart_button.text() == "Cancel restart"
    assert not window.force_quit and not window.closing
    assert not stopped and not fake.preparations
    window.restart_button.click()
    assert not window._restart_requested
    assert not stopped


@pytest.mark.parametrize("guard", ["save_current_draft", "save_sites_drafts", "retry_unsaved_response"])
def test_unsaved_work_blocks_preparation_and_keeps_restart_queued(desktop, monkeypatch, guard):
    window, fake = desktop
    monkeypatch.setattr(window, guard, lambda: False)
    window.apply_activation_status(fake.status)
    window.request_update_restart()
    assert window._restart_requested
    assert not window._restart_preparing
    assert not fake.preparations
    assert not window.closing
    assert "save your work first" in window.update_message.text()


def test_cancel_during_verification_does_not_close_or_launch(desktop, qtbot, monkeypatch):
    window, fake = desktop
    fake.release.clear()
    launched = []
    monkeypatch.setattr(app_module.subprocess, "Popen", lambda *args, **kwargs: launched.append(args))
    window.apply_activation_status(fake.status)
    window.request_update_restart()
    assert fake.preparing.wait(1)
    window.request_update_restart()
    assert not window._restart_requested
    fake.release.set()
    qtbot.waitUntil(lambda: not window._restart_preparing)
    assert not window.closing and not launched
    assert window._restart_command is None


def test_verification_failure_leaves_window_and_drafts_open(desktop, qtbot):
    window, fake = desktop
    fake.error = "The installed release failed content verification."
    window.composer.setPlainText("Keep this unsent question")
    window.apply_activation_status(fake.status)
    window.request_update_restart()
    qtbot.waitUntil(lambda: not window._restart_requested)
    assert not window.closing
    assert window.composer.toPlainText() == "Keep this unsent question"
    assert "failed content verification" in window.update_message.text()
    assert window.restart_button.text() == "Retry restart"


def test_restart_waits_for_save_then_spawns_verified_command_after_close_guards(desktop, qtbot, monkeypatch):
    window, fake = desktop
    window.composer.setPlainText("Unsent question kept across restart")
    window.sites_page.prompt.setPlainText("Unsent website change kept across restart")
    launched = []

    def launch(command, **kwargs):
        # Launch only after every close guard and while the saved store is still
        # inspectable. The child waits for this current PID to exit.
        assert window.closing
        assert window.store.load_draft("desktop")["text"] == "Unsent question kept across restart"
        launched.append((command, kwargs))
        return SimpleNamespace(pid=99999)

    monkeypatch.setattr(app_module.subprocess, "Popen", launch)
    window.apply_activation_status(fake.status)
    window.request_update_restart()
    qtbot.waitUntil(lambda: window.closing)
    assert len(launched) == 1
    assert launched[0][0] == [str(fake.status.installed.executable), "--wait-for-exit", str(os.getpid())]
    assert fake.preparations[0][1] == os.getpid()
    assert fake.preparations[0][2] != get_ident()
    with sqlite3.connect(window.config.home / "foundry.sqlite3") as connection:
        rows = connection.execute("SELECT text FROM drafts").fetchall()
    assert ("Unsent question kept across restart",) in rows


@pytest.mark.parametrize("failure", ["chat_draft", "site_draft", "partial_response", "phone_closing"])
def test_ignored_close_never_launches_a_prepared_command(desktop, monkeypatch, failure):
    window, fake = desktop
    launched = []
    monkeypatch.setattr(app_module.subprocess, "Popen", lambda *args, **kwargs: launched.append(args))
    if failure == "chat_draft":
        monkeypatch.setattr(window, "save_current_draft", lambda: False)
    elif failure == "site_draft":
        monkeypatch.setattr(window, "save_sites_drafts", lambda: False)
    elif failure == "partial_response":
        monkeypatch.setattr(window, "retry_unsaved_response", lambda: False)
    else:

        def blocked():
            raise RuntimeError("Phone access is still stopping.")

        monkeypatch.setattr(window.mobile, "close", blocked)
    window._restart_command = [str(fake.status.installed.executable), "--wait-for-exit", str(os.getpid())]
    window.force_quit = True
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    assert not window.closing
    assert not launched


def test_new_task_after_verification_discards_prepared_command_without_stopping_work(desktop, monkeypatch):
    window, fake = desktop
    window.apply_activation_status(fake.status)
    window._restart_requested = True
    window._restart_command = [str(fake.status.installed.executable), "--wait-for-exit", str(os.getpid())]
    window.worker = SimpleNamespace(isRunning=lambda: True)
    stopped = []
    monkeypatch.setattr(window, "stop_task", lambda: stopped.append(True))
    window.refresh_restart_state()
    assert window._restart_command is None
    assert window._restart_requested
    assert not stopped and not window.closing


def test_new_installed_target_discards_old_prepared_command(desktop, monkeypatch):
    window, fake = desktop
    window.apply_activation_status(fake.status)
    window._restart_command = [str(fake.status.installed.executable), "--wait-for-exit", str(os.getpid())]
    replacement = ReleaseIdentity("1.4.2", "3333333333333333", Path("C:/inert/newer/naadan.ai.exe"))
    status = ActivationStatus(
        fake.running, replacement, "restart_required", "Update installed — restart to finish"
    )
    window.apply_activation_status(status)
    assert window._restart_command is None


def test_launch_failure_reports_shortcut_recovery_with_saved_work(desktop, qtbot, monkeypatch):
    window, fake = desktop
    window.composer.setPlainText("Saved even if Windows cannot start the child")
    notices = []

    def denied(*args, **kwargs):
        raise OSError("Controlled Windows launch denial")

    monkeypatch.setattr(app_module.subprocess, "Popen", denied)
    monkeypatch.setattr(app_module.QMessageBox, "information", lambda *args: notices.append(args[2]))
    window.apply_activation_status(fake.status)
    window.request_update_restart()
    qtbot.waitUntil(lambda: window.closing)
    assert notices and "desktop shortcut" in notices[0]
    with sqlite3.connect(window.config.home / "foundry.sqlite3") as connection:
        assert (
            connection.execute("SELECT text FROM drafts WHERE key=?", ("desktop",))
            .fetchone()[0]
            .startswith("Saved even")
        )
