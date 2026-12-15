"""Color, rendering and state contracts for the local desktop theme."""

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QFrame

from local_foundry.app import Window
from local_foundry.config import Config
from local_foundry.lesson_visuals import django_request_visual, visual_fence
from local_foundry.theme import TOKENS, _contrast, accent_colors, palette, stylesheet
from local_foundry.ui.views.assistant_dialogs import MemoryDialog, ReminderDialog


@pytest.mark.parametrize("mode", ["dark", "light"])
@pytest.mark.parametrize("accent", [None, "#ffd54f", "#000000", "#ffffff", "#787878", "#12c8a3", "#000040"])
def test_citrus_palette_contrast(mode, accent):
    colors = TOKENS[mode]
    accents = accent_colors(mode, accent)
    assert accents["accent"] == (accent or colors["accent"])
    assert _contrast(accents["accent"], accents["on_accent"]) >= 4.5
    assert _contrast(accents["accent_hover"], accents["on_accent"]) >= 4.5
    for surface in [
        colors["bg"],
        colors["panel"],
        colors["user"],
        colors["elevated"],
        accents["accent_soft"],
    ]:
        assert _contrast(surface, accents["accent_text"]) >= 4.5
        assert _contrast(surface, colors["text"]) >= 4.5
    for key in ("bg", "panel", "sidebar", "elevated", "user"):
        assert _contrast(colors[key], colors["muted"]) >= 4.5
    assert _contrast(colors["problem_bg"], colors["danger"]) >= 4.5
    assert _contrast(colors["success_bg"], colors["success"]) >= 4.5
    scheme = palette(mode, accent)
    assert scheme.color(QPalette.ColorRole.Highlight).name() == accents["accent"]
    assert scheme.color(QPalette.ColorRole.HighlightedText).name() == accents["on_accent"]
    assert scheme.color(QPalette.ColorRole.Link).name() == accents["accent_text"]


def test_saved_accent_is_normalized_before_stylesheet_interpolation():
    for value in ("transparent", "not-a-color", "#124; } * { color: red", 123, []):
        assert accent_colors("dark", value) == accent_colors("dark")
    assert accent_colors("light", "red")["accent"] == "#ff0000"
    for mode in ("light", "dark"):
        qss = stylesheet(mode)
        assert "$" not in qss
        assert "QFrame#assistPanel" in qss and "QFrame#composerCard" in qss


def test_live_theme_switch_keeps_drafts_code_and_assistant_card(qtbot, tmp_path, monkeypatch):
    for method in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, method, lambda self: None)
    window = Window(Config(home=tmp_path / "profile", project_root=tmp_path / "projects"))
    qtbot.addWidget(window)
    window.resize(840, 660)
    window.show()
    qtbot.wait(25)
    try:
        for choice in window.suggestion_buttons:
            assert choice.height() >= choice.fontMetrics().height() + 20
        window.composer.setPlainText("Ordinary chat draft")
        source = "~~~python\nprint(42)\n~~~\n\n" + visual_fence(django_request_visual())
        reply = window.add_message("assistant", source)
        reply.finish()
        assert any(node.property("lessonEnd") for node in reply.findChildren(QFrame))
        window.nav.setCurrentRow(8)
        page = window.assistants.page
        page.example.click()
        page.send.click()
        page.composer.setPlainText("Assistant draft")
        reminder = window.assistants.inbox.reminders()[0]
        window.store.set_setting("accent", "#1133bb")
        for mode in ("light", "dark"):
            window.theme_select.setCurrentText(mode)
            qtbot.wait(25)
            assert window.property("themeMode") == mode
            assert window.store.setting("accent") == "#1133bb"
            assert TOKENS[mode]["code"] in reply.browser.toHtml()
            assert "print(42)" in reply.browser.toPlainText()
            assert reply.text == source
            assert page.composer.toPlainText() == "Assistant draft"
            assert window.composer.toPlainText() == "Ordinary chat draft"
            assert not page.send.icon().isNull() and not page.memory.icon().isNull()
            assert not page.styleSheet()
            assert page.transcript.findChild(QFrame, "assistCard").property("active")
            assert window.assistants.inbox.reminders() == [reminder]
            assert page.isVisible() and page.composer.isVisible()
            note = MemoryDialog(page, window.assistants.context)
            editor = ReminderDialog(page, reminder.created_at, reminder.schedule.timezone, lambda _: None)
            for dialog in (note, editor):
                dialog.show()
                assert dialog.palette().color(QPalette.ColorRole.Window).name() == TOKENS[mode]["bg"]
                dialog.reject()
    finally:
        window.close()
