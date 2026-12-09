"""Preferences widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QDialog,
)

from local_foundry.answer_preferences import (
    QUESTION_TEXT,
    get_preferences,
    set_preferences,
)
from local_foundry.chat_widgets import ChatMessage
from local_foundry.preferences_ui import STYLE_NAMES, AnswerPreferencesDialog

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def refresh_answer_style(window: MainWindow) -> None:
    if not hasattr(window, "answer_style_button"):
        return
    try:
        data = get_preferences(window.store, window.conversation_id)
    except LookupError:
        data = get_preferences(window.store)
    profile = data["profile"]
    name = STYLE_NAMES.get(profile["style"], "Step by step")
    window.answer_style_button.setText("Answer style: " + name)
    window.answer_style_button.setToolTip(f"Length: {profile['length']} · Familiarity: {profile['level']}")
    asked = data["state"] == "asked" and window.mode.currentText() == "Chat"
    question_messages: list[ChatMessage] = []
    for index in range(window.messages_layout.count()):
        transcript_item = window.messages_layout.itemAt(index)
        transcript_widget = transcript_item.widget() if transcript_item else None
        if isinstance(transcript_widget, ChatMessage) and transcript_widget.text == QUESTION_TEXT:
            question_messages.append(transcript_widget)
    for message in question_messages:
        message.setVisible(not asked or message is not question_messages[-1])
    window.messages_layout.removeWidget(window.preference_question)
    if asked:
        position = (
            window.messages_layout.indexOf(question_messages[-1]) + 1
            if question_messages
            else window.messages_layout.count()
        )
        window.messages_layout.insertWidget(position, window.preference_question)
        window.conversation_stack.setCurrentWidget(window.chat_scroll)
    window.preference_question.setVisible(asked)
    window.preference_question.setEnabled(not bool(window.worker and window.worker.isRunning()))
    if asked and not (window.worker and window.worker.isRunning()):
        window.task_status.setText("Choose answer style")
    window.study_followups.setVisible(
        not asked and window.mode.currentText() == "Chat" and bool(window.messages_layout.count())
    )


def edit_answer_preferences(window: MainWindow) -> None:
    if window.is_busy():
        return
    before = get_preferences(window.store, window.conversation_id)
    dialog = AnswerPreferencesDialog(before["profile"], window)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    try:
        with window.mobile.desktop_guard():
            data = set_preferences(
                window.store,
                window.conversation_id,
                dialog.profile(),
                use_for_new_chats=dialog.for_new_chats.isChecked(),
            )
            window.conversation_id = data["conversation_id"]
            window.save_current_draft()
        window.refresh_history()
        window.delete_chat_button.setVisible(window.conversation_id is not None)
        window.refresh_answer_style()
        if before["state"] == "asked":
            window.study_followup("Answer my previous question using this style.")
        window.statusBar().showMessage("Answer preferences saved for this chat.", 5000)
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        window.statusBar().showMessage(str(exc), 8000)


ACTIONS = (
    refresh_answer_style,
    edit_answer_preferences,
)
