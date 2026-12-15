"""Drafts widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QListWidgetItem,
)

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def save_current_draft(window: MainWindow) -> bool:
    if window.closing or window._draft_loading:
        return True
    try:
        window.conversations.save_draft(
            window.conversation_id,
            window.composer.toPlainText(),
            window.mode.currentText(),
        )
        window._draft_save_failed = False
        return True
    except (sqlite3.Error, OSError):
        window._draft_save_failed = True
        window.recovery_quit_button.show()
        window.statusBar().showMessage(
            "Your draft could not be saved. Keep this window open and check free disk space.", 15000
        )
        return False


def load_conversation_draft(window: MainWindow) -> None:
    saved = window.store.load_draft(window.draft_key(window.conversation_id))
    window.composer.setPlainText(saved["text"] if saved else "")
    if saved and window.mode.findText(saved.get("mode", "Chat")) >= 0:
        window.mode.setCurrentText(saved["mode"])


def restore_current_draft(window: MainWindow) -> None:
    if window.closing:
        return
    saved = window.store.load_draft("desktop")
    if not saved:
        return
    # A queued restore may finish after the user has already opened Assistants.
    assistants_open = window.pages.currentWidget() is window.assistants.page
    window._draft_loading = True
    conversation = saved.get("conversation_id")
    found = False
    for index in range(window.history.count()):
        item = window.history.item(index)
        if item.data(Qt.ItemDataRole.UserRole) == conversation:
            window.open_conversation(item)
            found = True
            break
    if conversation is not None and not found:
        rows = window.store.rows("SELECT id,title FROM conversations WHERE id=?", (conversation,))
        if rows:
            item = QListWidgetItem(rows[0]["title"])
            item.setData(Qt.ItemDataRole.UserRole, conversation)
            window.history.addItem(item)
            window.open_conversation(item)
    if window.mode.findText(saved.get("mode", "Chat")) >= 0:
        window.mode.setCurrentText(saved["mode"])
    window.composer.setPlainText(saved["text"])
    window.draft_timer.stop()
    window._draft_loading = False
    if assistants_open:
        window.nav.setCurrentRow(window.pages.indexOf(window.assistants.page))


def retry_last_message(window: MainWindow) -> None:
    if window.is_busy() or not window._retry_prompt:
        return
    if window.composer.toPlainText().strip():
        window.statusBar().showMessage("Your draft is safe. Send or clear it before retrying.", 6000)
        return
    window.mode.setCurrentText(window._retry_mode)
    window.composer.setPlainText(window._retry_prompt)
    window.send()


def use_suggestion(window: MainWindow, prompt: str, mode: str) -> None:
    if window.is_busy():
        return
    if window.composer.toPlainText().strip():
        window.statusBar().showMessage(
            "Your draft is safe. Send or clear it before choosing a suggestion.", 6000
        )
        return
    window.mode.setCurrentText(mode)
    window.composer.setPlainText(prompt)
    window.composer.setFocus()
    cursor = window.composer.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    window.composer.setTextCursor(cursor)


def study_followup(window: MainWindow, text: str) -> None:
    if window.is_busy():
        return
    if window.composer.toPlainText().strip():
        window.statusBar().showMessage(
            "Your current draft is safe. Send it or clear it before choosing a follow-up.", 10000
        )
        window.composer.setFocus()
        return
    window.mode.setCurrentText("Chat")
    window.composer.setPlainText(text)
    window.composer.setFocus()


ACTIONS = (
    save_current_draft,
    load_conversation_draft,
    restore_current_draft,
    retry_last_message,
    use_suggestion,
    study_followup,
)
