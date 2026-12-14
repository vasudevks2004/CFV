"""Desktop-only navigation and retained-request recovery contracts."""

from PySide6.QtCore import Qt

pytest_plugins = ("tests.test_sites_window",)


def test_contextual_sidebar_search_and_keyboard_navigation(desktop, qtbot):
    window = desktop()
    window.composer.setPlainText("Unsent chat text")
    window.sites_page.prompt.setPlainText("Unsent website request")
    assert window.nav.focusPolicy() == Qt.FocusPolicy.StrongFocus
    for theme in ("dark", "light"):
        window.change_theme(theme)
        window.resize(840, 660)
        window.nav.setCurrentRow(7)
        qtbot.wait(25)
        assert window.sidebar_stack.currentWidget() is window.sites_page.gallery_widget
        assert not window.history.isVisible()
        assert window.sites_page.gallery.isVisible()
        assert window.sites_page.splitter.widget(0) is not window.sites_page.gallery_widget
        window.focus_search()
        assert window.sites_page.search.hasFocus()
        window.nav.setCurrentRow(0)
        window.focus_search()
        assert window.search.hasFocus()
        assert not window.sites_page.gallery.isVisible()
        assert window.composer.toPlainText() == "Unsent chat text"
        assert window.sites_page.prompt.toPlainText() == "Unsent website request"


def test_feature_readiness_keeps_independent_status_and_discards_stale_results(desktop, monkeypatch):
    window = desktop()
    calls = []
    monkeypatch.setattr(window, "check_feature_readiness", lambda **kw: calls.append(kw))
    report = {
        "chat": {"ready": True, "message": "Chat model ready"},
        "website_generation": {"ready": False, "message": "Coding model missing"},
        "website_tools": {"ready": True, "message": "Browser and validators ready"},
    }
    window.apply_feature_readiness((window.api, window.config.model, window.config.coder), report)
    assert window.model_status.text() == "Chat model ready"
    assert "Unavailable" in window.sites_page.readiness_label.text()
    assert not window.sites_page.submit_button.isEnabled()
    assert window.sites_page.prompt.isEnabled()
    assert "Coding model missing" in window.readiness_diagnostics.toPlainText()
    window.apply_feature_readiness((object(), "old", "old"), {})
    assert window._feature_readiness == report


def test_recover_request_never_overwrites_unsent_changes_or_starts_a_job(desktop, monkeypatch):
    from PySide6.QtWidgets import QApplication

    window = desktop()
    page = window.sites_page
    monkeypatch.setattr(window.mobile.sites, "recover_request", lambda _: "Entire retained request")
    monkeypatch.setattr(
        window.mobile.sites,
        "submit",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("Recovery must stay draft-only")),
    )
    page.prompt.clear()
    window.recover_site_request("saved-site")
    assert page.prompt.toPlainText() == "Entire retained request"
    page.prompt.setPlainText("Different unsent edits")
    window.recover_site_request("saved-site")
    assert page.prompt.toPlainText() == "Different unsent edits"
    assert QApplication.clipboard().text() == "Entire retained request"


def test_work_explanation_is_visible_only_in_work_and_settings_show_running_version(desktop):
    window = desktop()
    assert not window.work_explanation.isVisible()
    window.nav.setCurrentRow(1)
    assert window.work_explanation.isVisible()
    assert "draft" in window.work_explanation.text() and "saves" in window.work_explanation.text()
    window.nav.setCurrentRow(6)
    assert "source run" in window.running_version.text()
    assert not window.advanced_settings.isVisible()


def test_denied_login_setting_does_not_break_opening(monkeypatch):
    import os

    if os.name != "nt":
        return
    import winreg

    from local_foundry.desktop_lifecycle import login_start_enabled

    def denied(*_args, **_kwargs):
        raise PermissionError("Denied Windows startup settings")

    monkeypatch.setattr(winreg, "OpenKey", denied)
    assert login_start_enabled() is False
