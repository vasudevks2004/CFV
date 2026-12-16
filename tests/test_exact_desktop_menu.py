"""Trusted clicks through the installed-app desktop menu routes."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenuBar

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from tests.test_exact_usability_clicks import _click, _js, _wait_board

pytest_plugins = ("tests.test_sites_window",)


def _menu_names(menu):
    return [entry.text().replace("&", "") for entry in menu.actions()]


def test_desktop_menu_has_real_menu_actions_and_history(qtbot, desktop):
    window = desktop()
    identifier = window.store.conversation("An existing chat")
    window.store.message(identifier, "user", "One message")
    window.refresh_history()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    menu = shell.desktop_menu
    assert isinstance(window.menuBar(), QMenuBar)
    assert _menu_names(window.menuBar()) == ["File", "Edit", "View", "Help"]
    _click(qtbot, shell, 'aside [data-naadan-action="history"]')
    _wait_board(qtbot, shell, "chat")
    _click(qtbot, shell, 'nav [data-naadan-action="work"]')
    _wait_board(qtbot, shell, "work")
    qtbot.waitUntil(menu.back.isEnabled)
    QTest.mouseClick(menu.back, Qt.MouseButton.LeftButton)
    _wait_board(qtbot, shell, "chat")
    assert window.conversation_id == identifier
    qtbot.waitUntil(menu.forward.isEnabled)
    QTest.mouseClick(menu.forward, Qt.MouseButton.LeftButton)
    _wait_board(qtbot, shell, "work")
    assert shell.stack.currentWidget() is shell.view


def test_menus_theme_sidebar_search_and_settings(qtbot, desktop):
    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    menu = shell.desktop_menu
    QTest.mouseClick(menu.sidebar, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: _js(qtbot, shell, '!!document.querySelector("[data-naadan-collapsed]")'))
    edit = window.menuBar().actions()[1].menu()
    next(a for a in edit.actions() if a.text() == "Search &chats").trigger()
    qtbot.waitUntil(lambda: _js(qtbot, shell, 'document.activeElement.getAttribute("aria-label")') == "Search chats")
    view = window.menuBar().actions()[2].menu()
    target = "light" if window.property("themeMode") == "dark" else "dark"
    next(a for a in view.actions() if a.text() == f"&{target.capitalize()} theme").trigger()
    qtbot.waitUntil(lambda: shell.view.loaded_key == f"home-{target}", timeout=10000)
    _wait_board(qtbot, shell, "home")
    assert menu._theme == target
    file = window.menuBar().actions()[0].menu()
    next(a for a in file.actions() if a.text() == "&Settings").trigger()
    qtbot.waitUntil(lambda: window.pages.currentIndex() == 6)
    qtbot.waitUntil(menu.back.isEnabled)
    QTest.mouseClick(menu.back, Qt.MouseButton.LeftButton)
    _wait_board(qtbot, shell, "home")
