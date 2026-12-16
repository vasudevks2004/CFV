"""Trusted keyboard and pointer interaction for compact exact-board search."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from tests.test_exact_usability_clicks import _click, _js, _wait_board

pytest_plugins = ("tests.test_sites_window",)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_compact_sidebar_search_preserves_filter(qtbot, desktop, theme):
    window = desktop()
    window.store.conversation("Alpha Notes")
    window.store.conversation("Beta Notes")
    window.refresh_history()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    if shell.view.loaded_key != f"home-{theme}":
        _click(qtbot, shell, f'[aria-label="{theme.capitalize()} mode"]')
        qtbot.waitUntil(lambda: shell.view.loaded_key == f"home-{theme}", timeout=8000)
        _wait_board(qtbot, shell, "home")
    toggle = "[data-naadan-search-toggle]"
    panel = "[data-naadan-search-panel]"
    field = 'input[aria-label="Search chats"]'
    assert _js(qtbot, shell, f'document.querySelector("{panel}").hidden')
    assert _js(qtbot, shell, f'Boolean(document.querySelector("aside.side > div:first-child {toggle} svg"))')
    _click(qtbot, shell, toggle)
    qtbot.waitUntil(lambda: _js(qtbot, shell, f"document.activeElement.matches('{field}')"))
    target = shell.view.focusProxy() or shell.view
    QTest.keyClicks(target, "Beta")
    qtbot.waitUntil(
        lambda: _js(qtbot, shell, f'document.querySelector("{toggle}").hasAttribute("data-filtered")')
    )
    QTest.keyClick(target, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: _js(qtbot, shell, f'document.querySelector("{panel}").hidden'))
    assert _js(qtbot, shell, f'document.activeElement.matches("{toggle}")')
    assert (
        _js(qtbot, shell, "document.querySelector('[data-naadan-history]').textContent.trim()")
        == "Beta Notes"
    )
    _click(qtbot, shell, '[aria-label="Collapse sidebar"]')
    qtbot.waitUntil(lambda: shell.bridge._sidebar_collapsed)
    assert shell.focus_history_search()
    qtbot.waitUntil(lambda: _js(qtbot, shell, f"document.activeElement.matches('{field}')"))
    assert _js(qtbot, shell, f"document.querySelector('{field}').value") == "Beta"
    QTest.keyClick(target, Qt.Key.Key_Escape)
    QTest.keyClick(target, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: _js(qtbot, shell, f"document.activeElement.matches('{field}')"))
