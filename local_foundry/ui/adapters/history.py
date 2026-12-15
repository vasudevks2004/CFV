"""History widget interactions; domain decisions live in controllers."""

from __future__ import annotations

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
        item.setSizeHint(QSize(180, 36))
        window.history.addItem(item)
        if row["id"] == window.conversation_id:
            window.history.setCurrentItem(item)
    window.history_empty.setText("No matching conversations." if query else "Your chats will appear here.")
    window.history_empty.setVisible(not rows)


def open_conversation(window: MainWindow, item: QListWidgetItem) -> None:
    if window.is_busy():
        return
    window.new_chat()
    window.conversation_id = item.data(Qt.ItemDataRole.UserRole)
    window.delete_chat_button.show()
    window.history.setCurrentItem(item)
    item.setSelected(True)
    window.conversation_title.setText(item.text())
    window.conversation_title.setToolTip(item.text())
    for row in window.store.messages(window.conversation_id):
        window.add_message(
            row["role"],
            row["content"] + (f"\n\n[{row['status']}]" if row["status"] != "finished" else ""),
        ).finish()
    window.study_followups.setVisible(bool(window.store.messages(window.conversation_id)))
    window.load_conversation_draft()
    saved_result = window.store.setting(f"work_result:{window.conversation_id}")
    if isinstance(saved_result, str):
        window.remember_work_result(saved_result)
    progress = window.store.setting(f"work_steps:{window.conversation_id}")
    steps = valid_progress(progress)
    if steps is not None:
        window.work_card.set_steps(steps)
        state = progress.get("state")
        if state in {"failed", "stopped"}:
            window.work_card.finish(state)
        window.work_card.show()
    window.refresh_answer_style()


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
