"""Sites through real desktop controls, with deterministic generation only."""

import io
import sqlite3
import time
import zipfile
from threading import Event, Thread
from urllib.parse import urljoin
from uuid import uuid4

import httpx
import pytest
from PySide6.QtGui import QCloseEvent

import local_foundry.app as app_module
from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.theme import load_fonts
from tests.test_site_jobs import ControlledBuild, checked_site


@pytest.fixture
def desktop(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    monkeypatch.setattr(Window, "poll_telemetry", lambda self: None)
    monkeypatch.setattr(Window, "restore_phone_access", lambda self: None)
    load_fonts()
    windows = []
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")

    def create():
        value = Window(config)
        qtbot.addWidget(value)
        value.show()
        windows.append(value)
        qtbot.wait(30)
        return value

    yield create
    for value in windows:
        if not value.closing:
            value.mobile.cancel_active()
            # The fixture callback completes before this loop advances.
            qtbot.waitUntil(lambda: not value.mobile.is_busy(), timeout=8000)  # noqa: B023
            value.force_quit = True
            value.close()


def completed(window, qtbot):
    qtbot.waitUntil(lambda: not window.mobile.is_busy(), timeout=8000)
    window.refresh_phone()


def test_sites_navigation_in_both_themes_and_narrow_window_preserves_chat(desktop, qtbot):
    window = desktop()
    window.composer.setPlainText("A separate unsent chat question")
    for mode in ["dark", "light"]:
        window.change_theme(mode)
        window.resize(840, 660)
        window.nav.setCurrentRow(7)
        qtbot.wait(40)
        assert window.page_title.text() == "Sites"
        assert window.pages.currentWidget() is window.sites_page
        assert window.nav.item(7).isHidden() is False
        assert window.sites_page.submit_button.isVisible()
        assert window.sites_page.prompt.width() >= 260
        assert window.sites_page.submit_button.rect().width() >= 80
        assert not window.delete_chat_button.isVisible()
        assert window.composer.toPlainText() == "A separate unsent chat question"
        window.nav.setCurrentRow(0)
        assert window.mode.currentText() == "Chat"
        window.nav.setCurrentRow(1)
        assert window.mode.currentText() == "Work · Plan & draft"


def test_new_title_and_separate_long_site_drafts_survive_restart(desktop):
    window = desktop()
    site = checked_site(window.mobile.sites.library)
    page = window.sites_page
    page.name.setText("Keep this title")
    page.prompt.setPlainText("New site draft " + "x" * 8100)
    window.open_site(site["id"])
    page.prompt.setPlainText("An unsent change for the saved site")
    window.composer.setPlainText("A chat draft stays separate")
    window.close()
    assert window.closing
    reopened = desktop()
    assert reopened.sites_page.name.text() == "Keep this title"
    assert len(reopened.sites_page.prompt.toPlainText()) > 8000
    reopened.open_site(site["id"])
    assert reopened.sites_page.prompt.toPlainText() == "An unsent change for the saved site"
    assert reopened.composer.toPlainText() == "A chat draft stays separate"


def test_submit_reports_actual_steps_and_preserves_later_unsent_change(desktop, qtbot, monkeypatch):
    controlled = ControlledBuild(waiting=True).install(monkeypatch)
    window = desktop()
    window.nav.setCurrentRow(7)
    page = window.sites_page
    page.name.setText("Requested title")
    page.prompt.setPlainText("Build a small website")
    page.submit_button.click()
    assert controlled.started.wait(2)
    assert page.site_id and page.state.text() == "Building…"
    assert window.task_status.text() == "Building site…"
    assert page.submit_button.isEnabled() is False
    previous_model = window.config.model
    window.select_model("must-not-switch-during-sites")
    assert window.config.model == previous_model
    page.prompt.setPlainText("A later request typed while building")
    page.prompt.moveCursor(page.prompt.textCursor().MoveOperation.End)
    window.refresh_phone()
    assert page.prompt.textCursor().atEnd()
    controlled.release.set()
    completed(window, qtbot)
    assert page.site_title.text() == "Requested title"
    assert page.version_picker.count() == 1
    assert page.prompt.toPlainText() == "A later request typed while building"
    assert "Controlled version saved" in page.activity.toPlainText()
    before = page.activity.toPlainText()
    window.refresh_phone()
    assert page.activity.toPlainText() == before
    assert window.store.rows("SELECT * FROM conversations") == []
    assert page.preview_button.isEnabled() and page.export_button.isEnabled()


def test_saved_preview_and_atomic_zip_export_use_selected_version(desktop, qtbot, monkeypatch, tmp_path):
    window = desktop()
    site = checked_site(window.mobile.sites.library)
    window.open_site(site["id"])
    folder = window.mobile.sites.library.version_folder(site["id"])
    (folder / "private.txt").write_text("must not be served", encoding="utf-8")
    opened = []
    monkeypatch.setattr(
        app_module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True
    )
    window.preview_site(site["id"])
    assert len(opened) == 1 and opened[0].startswith("http://127.0.0.1:")
    with httpx.Client(trust_env=False) as client:
        assert client.get(opened[0]).status_code == 200
        assert client.get(urljoin(opened[0], "/private.txt")).status_code == 404
        assert client.get(urljoin(opened[0], "/../site.json")).status_code == 404
    target = tmp_path / "site.zip"
    monkeypatch.setattr(app_module.QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    window.export_site(site["id"])
    data = target.read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert set(archive.namelist()) == {"index.html", "style.css", "app.js"}
    monkeypatch.setattr(app_module.QFileDialog, "getSaveFileName", lambda *args: ("", ""))
    window.export_site(site["id"])
    assert target.read_bytes() == data


def test_restore_keeps_request_and_version_history(desktop, qtbot, monkeypatch):
    ControlledBuild().install(monkeypatch)
    window = desktop()
    site = checked_site(window.mobile.sites.library)
    original = site["current_version_id"]
    window.open_site(site["id"])
    window.sites_page.prompt.setPlainText("Change the site")
    window.sites_page.submit_button.click()
    completed(window, qtbot)
    page = window.sites_page
    assert not page.prompt.toPlainText()
    assert page.version_picker.count() == 2
    page.prompt.setPlainText("Do not lose this later draft")
    page.version_picker.setCurrentIndex(page.version_picker.findData(original))
    page.restore_button.click()
    assert window.mobile.sites.library.get_site(site["id"])["current_version_id"] == original
    assert page.prompt.toPlainText() == "Do not lose this later draft"
    assert page.version_picker.count() == 2


def test_failed_draft_write_blocks_quit_and_retries_without_loss(desktop, monkeypatch):
    window = desktop()
    original = window.store.set_setting

    def failing(key, value):
        if key.startswith("sites_draft:"):
            raise sqlite3.OperationalError("disk full")
        return original(key, value)

    monkeypatch.setattr(window.store, "set_setting", failing)
    window.sites_page.prompt.setPlainText("Keep this important unsaved site request")
    close = QCloseEvent()
    window.closeEvent(close)
    assert not close.isAccepted() and not window.closing
    assert window._sites_pending_drafts
    monkeypatch.setattr(window.store, "set_setting", original)
    assert window.save_sites_drafts()
    assert window.store.setting("sites_draft:") == "Keep this important unsaved site request"
    assert window._sites_pending_drafts == {}


def test_rejected_create_does_not_transplant_or_clear_new_site_draft(desktop, monkeypatch):
    window = desktop()
    site = checked_site(window.mobile.sites.library)
    window.sites_page.prompt.setPlainText("A new site draft to keep")
    window.sites_page.name.setText("Keep new title")

    def reject(_body):
        raise ValueError("This request could not be accepted")

    monkeypatch.setattr(window.mobile.sites, "submit", reject)
    window.sites_page.submit_button.click()
    window.open_site(site["id"])
    assert window.sites_page.prompt.toPlainText() == ""
    window.sites_page.new_site()
    assert window.sites_page.prompt.toPlainText() == "A new site draft to keep"
    assert window.sites_page.name.text() == "Keep new title"


def test_activity_uses_plain_summaries_without_raw_project_records(desktop):
    window = desktop()
    page = window.sites_page
    page.show_event({"kind": "site_status", "text": '{"id": "private-project-record", "prompt": "request"}'})
    page.show_event({"kind": "spec", "text": '{"summary": "A small gardening website"}'})
    page.show_event({"kind": "tests", "text": '{"passed": true, "checks": {"browser": true}}'})
    page.show_event({"kind": "preview", "text": "http://127.0.0.1:12345"})
    assert page.activity.toPlainText() == (
        "Plan: A small gardening website\nWebsite checks passed.\nLocal browser preview is ready."
    )


def test_model_change_and_incoming_phone_build_share_the_admission_lock(desktop, qtbot, monkeypatch):
    ControlledBuild().install(monkeypatch)
    window = desktop()
    writing, attempting, accepted = Event(), Event(), Event()
    original = window.store.set_setting
    jobs = []

    def setting(key, value):
        if key == "model":
            writing.set()
            assert attempting.wait(2)
            time.sleep(0.05)
            assert not accepted.is_set(), "The phone build entered while the model was changing"
        return original(key, value)

    def incoming():
        assert writing.wait(2)
        attempting.set()
        jobs.append(
            window.mobile.sites.submit(
                {"title": "Incoming site", "prompt": "Build it", "request_id": str(uuid4())}
            )
        )
        accepted.set()

    monkeypatch.setattr(window.store, "set_setting", setting)
    phone = Thread(target=incoming, daemon=True)
    phone.start()
    window.select_model("Chosen before the incoming build")
    phone.join(3)
    assert not phone.is_alive() and accepted.is_set()
    completed(window, qtbot)
    assert window.config.model == window.store.setting("model") == "Chosen before the incoming build"
    assert window.mobile.sites.get_job(jobs[0]["id"])["state"] == "finished"


def test_unsaved_terminal_job_uses_saving_status_and_disables_stop(desktop, monkeypatch):
    window = desktop()
    site = checked_site(window.mobile.sites.library)
    window.open_site(site["id"])
    pending = {
        "id": str(uuid4()),
        "site_id": site["id"],
        "state": "finished",
        "events": [],
        "persistence_pending": True,
        "storage_warning": "Keep the app open until the report is saved.",
    }
    with monkeypatch.context() as temporary:
        temporary.setattr(window.mobile.sites, "is_busy", lambda: True)
        temporary.setattr(window.mobile.sites, "latest_job", lambda *args: pending)
        window.refresh_phone()
        assert window.task_status.text() == "Saving site status…"
        assert window.sites_page.state.text() == "Saving site status…"
        assert not window.stop.isEnabled() and not window.sites_page.stop_button.isEnabled()


def test_checks_tab_exposes_latest_failure_and_selected_saved_version(desktop):
    window = desktop()
    page = window.sites_page
    page.set_site(
        {
            "id": str(uuid4()),
            "title": "A checked website",
            "status": "failed",
            "current_version_id": "v1",
            "versions": [
                {"id": "v1", "checks_passed": True, "checks": {"passed": True, "checks": {"browser": True}}},
                {
                    "id": "v2",
                    "checks_passed": True,
                    "checks": {"passed": True, "checks": {"browser_phone": True}},
                },
            ],
            "last_attempt": {
                "status": "failed",
                "checks": {
                    "passed": False,
                    "checks": {"html_lint": False},
                    "errors": ["A heading is missing. <script>remains plain text</script>"],
                },
            },
        }
    )
    text = page.checks.toPlainText()
    assert page.checks.isReadOnly()
    assert "Latest build · failed" in text and "HTML structure: Not passed" in text
    assert "A heading is missing. <script>remains plain text</script>" in text
    assert "Desktop browser: Passed" in text and "Phone layout" not in text
    page.version_picker.setCurrentIndex(page.version_picker.findData("v2"))
    assert "Phone layout: Passed" in page.checks.toPlainText()
    assert "Desktop browser: Passed" not in page.checks.toPlainText()
