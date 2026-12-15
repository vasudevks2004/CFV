"""Navigation widget interactions; domain decisions live in controllers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QColorDialog,
)

from local_foundry.chat_widgets import ChatMessage
from local_foundry.theme import TOKENS, accent_colors, icon, palette, stylesheet

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

CHAT_WORK_DESTINATION_COUNT = 2
SITES_NAVIGATION_INDEX = 7


def toggle_composer_options(window: MainWindow) -> None:
    expanded = not window.composer_options.isVisible()
    window.composer_options.setVisible(expanded)
    window.mode.setVisible(expanded)


def sync_chat_mode(window: MainWindow, value: str) -> None:
    window.chat_mode_button.setChecked(value == "Chat")
    window.work_mode_button.setChecked(value != "Chat")
    window.work_card.setVisible(value == "Work · Plan & draft" or window._work_result_path is not None)
    window.work_explanation.setVisible(value == "Work · Plan & draft")
    window.answer_style_button.setVisible(value == "Chat")
    if (
        value in {"Chat", "Work · Plan & draft"}
        and hasattr(window, "pages")
        and window.nav.currentRow() < CHAT_WORK_DESTINATION_COUNT
    ):
        window.nav.blockSignals(True)
        window.nav.setCurrentRow(0 if value == "Chat" else 1)
        window.nav.blockSignals(False)
        window.pages.setCurrentIndex(0)
        window.page_title.setText("Chat" if value == "Chat" else "Work")
    window.refresh_answer_style()


def apply_theme(window: MainWindow) -> None:
    mode = window.store.setting("theme", "dark")
    if mode not in {"dark", "light"}:
        mode = "dark"
    accent = window.store.setting("accent")
    colors = accent_colors(mode, accent)
    window.setProperty("themeMode", mode)
    window.setProperty("themeAccent", colors["accent"])
    window.setPalette(palette(mode, accent))
    window.setStyleSheet(stylesheet(mode, accent))
    window.assistants.page.apply_theme(mode, accent)
    for message in window.messages_widget.findChildren(ChatMessage):
        message.apply_theme(mode)
    if window.visual_panel is not None:
        window.visual_panel.apply_theme()
    _theme_icons(window, mode, colors["accent_text"])


def _theme_icons(window: MainWindow, mode: str, highlight: str) -> None:
    for index, name in enumerate(
        [
            "message-square",
            "folder-code",
            "image",
            "brain",
            "sparkles",
            "plug",
            "settings",
            "folder-code",
            "sparkles",
        ]
    ):
        glyph = icon(name, TOKENS[mode]["muted"])
        glyph.addPixmap(icon(name, highlight).pixmap(22, 22), QIcon.Mode.Selected)
        window.nav.item(index).setIcon(glyph)
    window.new_chat_button.setIcon(icon("message-square", highlight))
    window.call_button.setIcon(icon("call", highlight))
    for suggestion, name in zip(
        window.suggestion_buttons, ["folder-code", "sparkles", "brain"], strict=False
    ):
        suggestion.setIcon(icon(name, highlight))


def navigate(window: MainWindow, index: int) -> None:
    window.pages.setCurrentIndex(0 if index == 1 else index)
    if index < CHAT_WORK_DESTINATION_COUNT and not (window.worker and window.worker.isRunning()):
        window.mode.setCurrentText("Chat" if index == 0 else "Work · Plan & draft")
    window.page_title.setText(window.nav.item(index).text())
    window.conversation_title.setVisible(index < CHAT_WORK_DESTINATION_COUNT)
    window.delete_chat_button.setVisible(
        index < CHAT_WORK_DESTINATION_COUNT and window.conversation_id is not None
    )
    window.sidebar_stack.setCurrentIndex(1 if index == SITES_NAVIGATION_INDEX else 0)
    if window.pages.currentWidget() is window.assistants.page:
        window.assistants.open()
    if index == SITES_NAVIGATION_INDEX:
        window.refresh_sites()
        if window.background_enabled:
            window.check_feature_readiness()


def focus_search(window: MainWindow) -> None:
    selected_search = (
        window.sites_page.search if window.nav.currentRow() == SITES_NAVIGATION_INDEX else window.search
    )
    selected_search.setFocus()


def show_workspace(window: MainWindow) -> None:
    window.nav.setCurrentRow(1)
    window.pages.setCurrentIndex(1)
    window.page_title.setText("Project workspace")
    window.conversation_title.hide()
    window.delete_chat_button.hide()


def change_theme(window: MainWindow, value: str) -> None:
    window.store.set_setting("theme", value)
    window.apply_theme()


def choose_accent(window: MainWindow) -> None:
    mode = window.property("themeMode") or "dark"
    current = accent_colors(mode, window.store.setting("accent"))
    color = QColorDialog.getColor(QColor(current["accent"]), window)
    if color.isValid():
        window.store.set_setting("accent", color.name())
        window.apply_theme()


def open_settings(window: MainWindow) -> None:
    window.nav.setCurrentRow(6)


def open_plugins(window: MainWindow) -> None:
    window.nav.setCurrentRow(5)


def change_background(window: MainWindow, enabled: bool) -> None:
    window.store.set_setting("background_enabled", enabled)


def check_website_readiness(window: MainWindow) -> None:
    window.check_feature_readiness(force=True)


ACTIONS = (
    open_settings,
    open_plugins,
    change_background,
    check_website_readiness,
    toggle_composer_options,
    sync_chat_mode,
    apply_theme,
    navigate,
    focus_search,
    show_workspace,
    change_theme,
    choose_accent,
)
