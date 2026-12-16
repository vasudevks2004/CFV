"""Exercise real gestures through the sealed Sites editor with a controlled local build."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from tests.test_exact_usability_clicks import _click, _js, _wait_board
from tests.test_site_jobs import ControlledBuild, checked_site

pytest_plugins = ("tests.test_sites_window",)


def _field(qtbot, shell, selector, text):
    _click(qtbot, shell, selector)
    w = shell.view.focusProxy() or shell.view
    QTest.keyClick(w, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(w, text)


def _wait_editor(qtbot, shell):
    qtbot.waitUntil(lambda: _js(qtbot, shell, '!!document.querySelector("[data-naadan-sites-editor]")'))
    assert shell.stack.currentWidget() is shell.view


def _go_sites(qtbot, shell):
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'nav [data-naadan-action="sites"]')
    _wait_board(qtbot, shell, "sites")


def test_stays_in_new_sites_editor_while_building_and_keeps_next_draft(qtbot, desktop, monkeypatch):
    controlled = ControlledBuild(waiting=True).install(monkeypatch)
    window = desktop()
    window.sites_page.set_readiness(True, True)
    shell = enable_exact_desktop(window)
    _go_sites(qtbot, shell)
    _click(qtbot, shell, '[data-naadan-action="workspace-new-site"]')
    _wait_editor(qtbot, shell)
    try:
        _field(qtbot, shell, '[data-naadan-site-name]', 'QA studio')
        _field(qtbot, shell, '[data-naadan-site-prompt]', 'Build the first studio page')
        _click(qtbot, shell, '[data-naadan-action="workspace-sites-submit"]')
        qtbot.waitUntil(controlled.started.is_set, timeout=4000)
        _wait_editor(qtbot, shell)
        qtbot.waitUntil(lambda: _js(qtbot, shell, '''(() => {
          return !!document.querySelector('[data-naadan-action="workspace-sites-stop"]').getClientRects().length
                 && document.querySelector('[data-naadan-action="workspace-sites-submit"]').disabled;
        })()'''), timeout=4000)
        _field(qtbot, shell, '[data-naadan-site-prompt]', 'An unsent follow-up while building')
        qtbot.waitUntil(lambda: window.sites_page.prompt.toPlainText() == 'An unsent follow-up while building')
        controlled.release.set()
        qtbot.waitUntil(lambda: not window.mobile.is_busy(), timeout=5000)
        window.refresh_phone()
        qtbot.waitUntil(lambda: _js(qtbot, shell, '''document.querySelector(
            '[data-naadan-site-version]').options[0].value !== '' '''), timeout=4000)
        assert _js(qtbot, shell, 'document.querySelector("[data-naadan-site-prompt]").value') == (
            'An unsent follow-up while building'
        )
        _click(qtbot, shell, '[data-naadan-action="workspace-sites-back"]')
        qtbot.waitUntil(lambda: _js(qtbot, shell, 'Boolean(document.querySelector(".pg .scard")?.getClientRects().length)'))
        _click(qtbot, shell, '.pg [data-naadan-action="workspace-site"]')
        _wait_editor(qtbot, shell)
        assert _js(qtbot, shell, 'document.querySelector("[data-naadan-site-prompt]").value') == (
            'An unsent follow-up while building'
        )
    finally:
        controlled.release.set()


def test_preview_and_history_use_existing_controls_without_old_shell(qtbot, desktop, monkeypatch):
    window = desktop()
    site = checked_site(window.mobile.sites.library)
    calls = []
    monkeypatch.setattr(window, "preview_site", lambda *value: calls.append(value))
    shell = enable_exact_desktop(window)
    _go_sites(qtbot, shell)
    _click(qtbot, shell, '.pg [data-naadan-action="workspace-site"]')
    _wait_editor(qtbot, shell)
    _click(qtbot, shell, '[data-naadan-action="workspace-sites-phone"]')
    qtbot.waitUntil(lambda: window.sites_page.viewport_width == 390)
    _click(qtbot, shell, '[data-naadan-action="workspace-sites-details"]')
    qtbot.waitUntil(lambda: window.sites_page.details_dialog.isVisible())
    window.sites_page.details_dialog.close()
    _click(qtbot, shell, '[data-naadan-action="workspace-sites-preview"]')
    qtbot.waitUntil(lambda: calls == [(site["id"], site["current_version_id"])])
    assert shell.stack.currentWidget() is shell.view
