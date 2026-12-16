"""Offscreen main Home and unchanged Preview behavior."""

import pytest
from PySide6.QtWidgets import QPushButton

from local_foundry import preview
from local_foundry.app import Window
from local_foundry.config import Config


@pytest.fixture
def launch(qtbot, tmp_path, monkeypatch):
    for name in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, name, lambda self: None)
    windows = []

    def open_window(is_preview=False):
        monkeypatch.setattr(preview, "active", lambda: is_preview)
        window = Window(Config(home=tmp_path / "profile", project_root=tmp_path / "projects"))
        qtbot.addWidget(window)
        windows.append(window)
        window.show()
        qtbot.wait(50)
        return window

    yield open_window
    for window in windows:
        window.force_quit = True
        window.close()


def test_main_home_keeps_prompt_responsive_and_uses_real_only_cards(launch, qtbot):
    window = launch()
    assert window.home_controls.isVisible()
    assert not window.home_cards.resume[1].isEnabled()
    assert not window.home_controls.model.isEnabled()
    window.resize(1440, 900)
    qtbot.wait(50)
    assert window.composer_card.width() == 760
    window.resize(840, 660)
    qtbot.wait(50)
    assert window.width() == 840
    assert 490 <= window.composer_card.width() < 600
    assert [chip.text() for chip in window.suggestion_buttons] == [
        "Explain this codebase", "Write a Python script", "Summarize a PDF", "Debug an error"
    ]
    before = window.composer
    window.composer.setPlainText("An unsent draft")
    window.add_message("user", "Other conversation")
    assert not window.home_controls.isVisible()
    assert window.composer is before and window.composer.toPlainText() == "An unsent draft"


def test_home_theme_sidebar_and_local_models(launch, qtbot):
    window = launch()
    for mode in ("light", "dark"):
        window.change_theme(mode)
        assert window.property("themeMode") == mode
    sidebar = window.home_shell[1]
    sidebar.collapse_sidebar()
    assert sidebar.width() == 44
    assert [b.accessibleName() for b in sidebar.findChildren(QPushButton) if b.isVisible()] == [
        "Expand sidebar"
    ]
    assert window.nav.item(0).isHidden() and not window.nav.item(1).isHidden()
    assert not window.nav.item(7).isHidden() and not window.nav.item(8).isHidden()
    window.focus_search()
    assert sidebar.width() == 264
    assert window.search.isVisible()
    window.show_models(["local-test:1"], "Verified synthetic inventory")
    assert window.home_controls.model.itemText(0) == "local-test:1"
    assert window.home_cards.models[0].text() == "local-test:1"


def test_preview_still_has_previous_home_and_composer(launch):
    window = launch(is_preview=True)
    assert not hasattr(window, "home_controls")
    assert window.suggestion_buttons[0].text() == "Write a draft"
    assert window.call_button.isVisible()


def test_home_has_one_top_bar_and_real_code_mode(launch):
    window = launch()
    page = window.home_shell[2]
    assert not window.page_title.isVisible()
    assert window.home_controls.isVisible()
    assert not window.answer_style_button.isVisible()
    assert not window.model_status.isVisible()
    assert window.call_button.isVisible()
    assert page._home_chat_mode.isChecked()
    page._home_code_mode.click()
    assert window.mode.currentText() == "Code"
    assert page._home_code_mode.isChecked()
    assert window.home_controls.isVisible()
    page._home_chat_mode.click()
    assert window.mode.currentText() == "Chat"
    window.add_message("user", "Continue ordinary Chat")
    assert window.page_title.isVisible()
    assert not window.home_controls.isVisible()
    assert window.answer_style_button.isVisible()
    assert window.model_status.isVisible()
    assert page._home_code_mode.isVisible()


def test_main_settings_gear_returns_to_previous_page_and_preserves_draft(launch):
    window = launch()
    sidebar, chat = window.home_shell[1:]
    chat._home_code_mode.click()
    window.composer.setPlainText("Code mode draft")
    sidebar._settings.click()
    assert window.pages.currentIndex() == 6
    sidebar._settings.click()
    assert window.pages.currentIndex() == 0
    assert window.mode.currentText() == "Code"
    assert window.composer.toPlainText() == "Code mode draft"
    window.nav.setCurrentRow(8)
    assert window.pages.currentIndex() == 8
    sidebar._settings.click()
    assert window.pages.currentIndex() == 6
    sidebar._settings.click()
    assert window.pages.currentIndex() == 8
