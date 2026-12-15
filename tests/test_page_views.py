"""Page intent contracts run without constructing a backend or MainWindow."""

from pathlib import Path

import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QLineEdit, QPushButton, QWidget

from local_foundry.config import Config
from local_foundry.ui.views.chat import ChatPage
from local_foundry.ui.views.header import HeaderView
from local_foundry.ui.views.images import ImagesPage
from local_foundry.ui.views.memory import MemoryPage
from local_foundry.ui.views.recipes import RecipesPage
from local_foundry.ui.views.settings import SettingsPage
from local_foundry.ui.views.sidebar import SidebarView
from local_foundry.ui.views.workspace import WorkspacePage


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(home=tmp_path / "data", project_root=tmp_path / "projects")


@pytest.mark.parametrize(
    "page_type",
    [ChatPage, WorkspacePage, ImagesPage, MemoryPage, RecipesPage, SettingsPage, SidebarView, HeaderView],
)
def test_pages_construct_without_services_and_export_their_compatibility_fields(
    qtbot, config: Config, page_type: type[QWidget]
) -> None:
    if page_type is ChatPage:
        page = ChatPage(config)
    elif page_type is SettingsPage:
        page = SettingsPage(config, {}, False)
    else:
        page = page_type()
    qtbot.addWidget(page)
    assert all(hasattr(page, name) for name in page.EXPORTED_FIELDS)
    assert not config.home.exists()
    assert not config.project_root.exists()
    assert not hasattr(page, "host")


def test_chat_suggestion_is_an_intent_and_does_not_overwrite_the_editor(qtbot, config: Config) -> None:
    page = ChatPage(config)
    qtbot.addWidget(page)
    page.composer.setPlainText("Keep this unsent draft")
    received = QSignalSpy(page.suggestion_requested)
    page.suggestion_buttons[0].click()
    assert received.count() == 1
    assert received.at(0) == ["Help me write a clear draft about ", "Work · Plan & draft"]
    assert page.composer.toPlainText() == "Keep this unsent draft"


def test_chat_send_and_mode_controls_emit_without_starting_work(qtbot, config: Config) -> None:
    page = ChatPage(config)
    qtbot.addWidget(page)
    sent = QSignalSpy(page.send_requested)
    mode = QSignalSpy(page.mode_changed)
    page.composer.setPlainText("A local request")
    page.send_button.click()
    page.work_mode_button.click()
    assert sent.count() == 1
    assert mode.at(0) == ["Work · Plan & draft"]
    assert page.composer.toPlainText() == "A local request"


def test_settings_snapshot_stays_read_only_and_credentials_keep_password_display(
    qtbot, config: Config
) -> None:
    snapshot = {"theme": "light", "background_enabled": False, "explanation_style": "concise"}
    page = SettingsPage(config, snapshot, True)
    qtbot.addWidget(page)
    assert page.theme_select.currentText() == "light"
    assert not page.background_toggle.isChecked()
    assert page.login_toggle.isChecked()
    assert page.advanced_settings.isHidden()
    assert page.network_key.echoMode() == QLineEdit.EchoMode.Password
    assert page.network_bearer.echoMode() == QLineEdit.EchoMode.Password
    assert not page.enable_network.isChecked()
    page.theme_select.setCurrentText("dark")
    assert snapshot["theme"] == "light"


def test_settings_actions_emit_intents_without_creating_profile_data(qtbot, config: Config) -> None:
    page = SettingsPage(config, {}, False)
    qtbot.addWidget(page)
    backup = QSignalSpy(page.backup_requested)
    background = QSignalSpy(page.background_changed)
    action = next(item for item in page.findChildren(QPushButton) if item.text() == "Back up now")
    action.click()
    page.background_toggle.setChecked(False)
    assert backup.count() == 1
    assert background.at(0) == [False]
    assert not config.home.exists()


def test_sidebar_keeps_existing_destinations_and_emits_navigation(qtbot) -> None:
    page = SidebarView()
    qtbot.addWidget(page)
    changed = QSignalSpy(page.navigate_requested)
    assert [page.nav.item(index).text() for index in range(page.nav.count())] == [
        "Chat",
        "Work",
        "Images",
        "Memory",
        "Recipes",
        "Plugins",
        "Settings",
        "Sites",
        "Assistants",
    ]
    page.nav.setCurrentRow(7)
    assert changed.at(0) == [7]


def test_header_phone_action_and_idle_controls(qtbot) -> None:
    page = HeaderView()
    qtbot.addWidget(page)
    requested = QSignalSpy(page.phone_requested)
    page.connect_phone_button.click()
    assert requested.count() == 1
    assert page.stop.isHidden() and not page.stop.isEnabled()
    assert page.retry_button.isHidden()
    assert page.update_banner.isHidden()
