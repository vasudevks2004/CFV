import threading

import httpx
import pytest
from PySide6.QtCore import Qt

from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.events import State
from local_foundry.plugins import PluginManager
from local_foundry.theme import load_fonts


@pytest.fixture
def plugin_window(qtbot, tmp_path, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": 123, "login": "fixture-account"})
        return httpx.Response(200, json=[{"name": "fixture-repo", "description": "A repository"}])

    manager = PluginManager(transport=httpx.MockTransport(handler))
    monkeypatch.setattr("local_foundry.app.PluginManager", lambda indicator, **kwargs: manager)
    monkeypatch.setattr(Window, "refresh_models", lambda self: None)
    load_fonts()
    window = Window(Config(home=tmp_path / "data", project_root=tmp_path / "projects"))
    qtbot.addWidget(window)
    window.nav.setCurrentRow(5)
    window.show()
    yield window, manager, requests
    window.close()


def select_github(page):
    page.search.clear()
    for index in range(page.catalog.count()):
        item = page.catalog.item(index)
        if item.data(Qt.ItemDataRole.UserRole) == "github":
            page.catalog.setCurrentItem(item)
            return
    raise AssertionError("GitHub missing from Plugins catalog")


def test_plugins_connect_load_add_to_draft_and_disconnect(plugin_window, qtbot):
    window, manager, requests = plugin_window
    page = window.plugins_page
    assert window.page_title.text() == "Plugins"
    assert len(manager.snapshot()) == 0
    assert requests == []
    assert page.catalog.count() == 6
    page.search.setText("notion")
    assert page.catalog.count() == 1
    select_github(page)
    # Non-secret deterministic credential fixture used to test rejection and redaction.
    token = "ghp_fixture_for_ui_tests_only_12345678"  # noqa: S105
    page.token.setText(token)
    qtbot.mouseClick(page.connect_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.send_button.isEnabled() and manager.connection("github") is not None)
    assert page.token.text() == ""
    assert "fixture-account" in page.status.text()
    qtbot.mouseClick(page.load_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.send_button.isEnabled() and "fixture-repo" in page.output.toPlainText())
    window.composer.setPlainText("Summarize my repositories.")
    qtbot.mouseClick(page.use_button, Qt.MouseButton.LeftButton)
    assert window.pages.currentIndex() == 0
    assert window.composer.toPlainText().startswith("Summarize my repositories.")
    assert "fixture-repo" in window.composer.toPlainText()
    assert token not in window.composer.toPlainText()
    assert window.conversation_id is None
    assert window.store.rows("SELECT * FROM messages") == []
    window.nav.setCurrentRow(5)
    qtbot.mouseClick(page.disconnect_button, Qt.MouseButton.LeftButton)
    assert manager.connection("github") is None
    assert not page.load_button.isEnabled()
    assert not page.use_button.isEnabled()
    assert page.output.toPlainText() == ""


def test_plugins_rejected_credentials_remain_disconnected(plugin_window, qtbot, monkeypatch):
    window, manager, requests = plugin_window
    page = window.plugins_page
    select_github(page)

    def reject(*args, **kwargs):
        raise ValueError("GitHub rejected the token. Check its permissions.")

    monkeypatch.setattr(manager, "connect", reject)
    page.token.setText("fixture-secret")
    qtbot.mouseClick(page.connect_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.send_button.isEnabled() and window.task_state == State.FAILED)
    assert manager.connection("github") is None
    assert "rejected" in page.status.text().lower()
    assert not page.load_button.isEnabled()
    assert "fixture-secret" not in page.output.toPlainText()
    assert requests == []


def test_plugin_connect_can_be_stopped(plugin_window, qtbot, monkeypatch):
    window, manager, requests = plugin_window
    page = window.plugins_page
    select_github(page)
    started = threading.Event()

    def waiting(provider, token, endpoint="", api_key="", cancel=None):
        started.set()
        assert cancel is not None
        cancel.event.wait(5)
        cancel.check()

    monkeypatch.setattr(manager, "connect", waiting)
    page.token.setText("fixture-secret")
    qtbot.mouseClick(page.connect_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(started.is_set)
    qtbot.mouseClick(window.stop, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.send_button.isEnabled() and window.task_state == State.STOPPED)
    assert manager.connection("github") is None
    assert "stopped" in page.status.text().lower()
    assert page.connect_button.isEnabled()
    assert requests == []
