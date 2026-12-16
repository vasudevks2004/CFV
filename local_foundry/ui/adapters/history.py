"""History widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import (
    QListWidgetItem,
    QMenu,
    QMessageBox,
)

from local_foundry.chat_widgets import ChatMessage
from local_foundry.controllers.work import valid_progress

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

MAX_WORK_STEPS = 12
MAX_WORK_STEP_TITLE_LENGTH = 160
_NATIVE_FALLBACK_ROWS = 30
_NATIVE_FALLBACK_CHARS = 24_000


def history_menu(window: MainWindow, position: QPoint) -> None:
    item = window.history.itemAt(position)
    if item is None:
        return
    menu = QMenu(window)
    action = menu.addAction("Delete conversation…")
    if menu.exec(window.history.viewport().mapToGlobal(position)) == action:
        window.delete_chat(item.data(Qt.ItemDataRole.UserRole))


def delete_chat(window: MainWindow, conversation: int | None = None) -> None:
    if window.is_busy():
        return
    target = (
        window.conversation_id if conversation is None or isinstance(conversation, bool) else conversation
    )
    if target is None:
        return
    if (
        QMessageBox.question(
            window,
            "Delete conversation?",
            "Delete this conversation and all its messages? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    try:
        window.mobile.delete_conversation(target)
    except RuntimeError as exc:
        window.statusBar().showMessage(str(exc), 5000)
        return
    if target == window.conversation_id:
        window.new_chat()
    window.refresh_history()


def new_chat(window: MainWindow) -> None:
    if window.is_busy():
        return
    window.reader.stop()
    window.save_current_draft()
    window.nav.setCurrentRow(0)
    window.conversation_id = None
    window._exact_native_history_pending = False
    window.delete_chat_button.hide()
    window.work_progress.clear()
    window.work_card.reset()
    window.work_card.hide()
    window._work_result_path = None
    window._work_message_id = None
    window._retry_prompt = ""
    window.retry_button.hide()
    window.study_followups.hide()
    window.conversation_title.setText("New conversation")
    window.conversation_title.setToolTip("")
    # The shared interactive question belongs to this window, not to the
    # transcript widgets that are destroyed when a conversation changes.
    window.messages_layout.removeWidget(window.preference_question)
    window.preference_question.hide()
    while window.messages_layout.count():
        item = window.messages_layout.takeAt(0)
        child = item.widget() if item else None
        if child:
            child.deleteLater()
    window.conversation_stack.setCurrentWidget(window.empty_state)
    window.chat_scroll.to_end()
    window.history.clearSelection()
    window.composer.setFocus()
    window.load_conversation_draft()
    window.refresh_answer_style()


def refresh_history(window: MainWindow, *args: object) -> None:
    window.history.clear()
    query = window.search.text().strip()
    rows = window.conversations.history(query)
    for row in rows:
        item = QListWidgetItem(row["title"])
        item.setData(Qt.ItemDataRole.UserRole, row["id"])
        item.setToolTip(row["title"])
        item.setSizeHint(QSize(180, 26 if hasattr(window, "home_shell") else 36))
        window.history.addItem(item)
        if row["id"] == window.conversation_id:
            window.history.setCurrentItem(item)
    window.history_empty.setText("No matching conversations." if query else "Your chats will appear here.")
    window.history_empty.setVisible(not rows)
    if hasattr(window, "home_cards"):
        from local_foundry.ui.home_dashboard import update_last_work

        update_last_work(window)


def open_conversation(window: MainWindow, item: QListWidgetItem, *, lazy_native: bool | None = None) -> None:
    if window.is_busy():
        return
    conversation = item.data(Qt.ItemDataRole.UserRole)
    title = item.text()
    # Don't keep using a Qt item after changing the active route or selection.
    if type(conversation) is not int or conversation < 1 or not window.save_current_draft():
        return
    window.new_chat()
    window.conversation_id = conversation
    window.delete_chat_button.show()
    for index in range(window.history.count()):
        row_item = window.history.item(index)
        if row_item.data(Qt.ItemDataRole.UserRole) == conversation:
            window.history.setCurrentItem(row_item)
            break
    window.conversation_title.setText(title)
    window.conversation_title.setToolTip(title)
    if lazy_native is None:
        shell = getattr(window, "exact_shell", None)
        lazy_native = bool(shell is not None and shell.enabled)
    if lazy_native:
        # The sealed chat view reads this conversation directly from SQLite. Avoid
        # parsing and instantiating a second hidden Qt transcript on the GUI thread.
        window._exact_native_history_pending = True
        window.conversation_stack.setCurrentWidget(window.chat_scroll)
    else:
        _load_saved_messages(window)
    window.load_conversation_draft()
    saved_result = _read_optional_history_setting(window, "work_result")
    if isinstance(saved_result, str):
        try:
            path, relative = window.work_results.validate(saved_result)
        except (ValueError, OSError, sqlite3.Error):
            pass  # A missing/invalid attachment must not block its saved chat.
        else:
            window._work_result_path = path
            window.work_card.set_result(relative)
            window.work_card.show()
    progress = _read_optional_history_setting(window, "work_steps")
    steps = valid_progress(progress)
    if steps is not None:
        window.work_card.set_steps(steps)
        state = progress.get("state")
        if state in {"failed", "stopped"}:
            window.work_card.finish(state)
        window.work_card.show()
    window.refresh_answer_style()


def _read_optional_history_setting(window: MainWindow, key: str):
    try:
        return window.store.setting(f"{key}:{window.conversation_id}")
    except (ValueError, TypeError, OSError, sqlite3.Error):
        return None


def _saved_message_text(row) -> str:
    return row["content"] + (f"\n\n[{row['status']}]" if row["status"] != "finished" else "")


def _load_saved_messages(window: MainWindow) -> None:
    rows = window.store.messages(window.conversation_id)
    for row in rows:
        window.add_message(row["role"], _saved_message_text(row)).finish()
    window.study_followups.setVisible(bool(rows))


def restore_native_history(window: MainWindow) -> None:
    if not getattr(window, "_exact_native_history_pending", False) or window.pages.currentIndex() != 0:
        return
    window._exact_native_history_pending = False
    try:
        newest = window.store.rows(
            "SELECT role,substr(content,1,?) AS content,status FROM messages "
            "WHERE conversation_id=? AND role IN ('user','assistant') ORDER BY id DESC LIMIT ?",
            (_NATIVE_FALLBACK_CHARS, window.conversation_id, _NATIVE_FALLBACK_ROWS),
        )
    except (OSError, sqlite3.Error):
        window.statusBar().showMessage("The saved conversation could not be read. Your chats were not changed.", 10000)
        return
    # Any live native widgets already represent admitted messages; replace only
    # on a settled conversation, otherwise leave them in place until completion.
    if window.live_response_id is not None:
        window._exact_native_history_pending = True
        return
    window.messages_layout.removeWidget(window.preference_question)
    window.preference_question.hide()
    while window.messages_layout.count():
        item = window.messages_layout.takeAt(0)
        if item is not None and item.widget() is not None:
            item.widget().deleteLater()
    for row in reversed(newest):
        widget = ChatMessage(
            row["role"], _saved_message_text(row), window.messages_widget,
            reader=window.reader, plain_history=True,
        )
        window.messages_layout.addWidget(widget)
        widget.finish()
    window.study_followups.setVisible(bool(newest))
    window.chat_scroll.to_end()


def add_message(window: MainWindow, role: str, text: str) -> ChatMessage:
    window.conversation_stack.setCurrentWidget(window.chat_scroll)
    message = ChatMessage(role, text, window.messages_widget, reader=window.reader)
    window.messages_layout.addWidget(message)
    return message


ACTIONS = (
    history_menu,
    delete_chat,
    new_chat,
    refresh_history,
    open_conversation,
    add_message,
)
