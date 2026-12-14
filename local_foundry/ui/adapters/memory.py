"""Memory widget interactions; domain decisions live in controllers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QInputDialog,
    QListWidgetItem,
    QMessageBox,
)

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def refresh_memory(window: MainWindow) -> None:
    window.memory_list.clear()
    for row in window.memory_controller.rows():
        item = QListWidgetItem(f"#{row['id']}  {row['content']}")
        item.setData(Qt.ItemDataRole.UserRole, row)
        window.memory_list.addItem(item)


def add_memory(window: MainWindow) -> None:
    text = window.memory_text.toPlainText().strip()
    if text:
        window.memory_controller.add_approved(text)
        window.memory_text.clear()
        window.refresh_memory()


def edit_memory(window: MainWindow) -> None:
    selected = window.memory_list.currentItem()
    if selected:
        row = selected.data(Qt.ItemDataRole.UserRole)
        text, approved = QInputDialog.getMultiLineText(
            window, "Approve memory edit", "Remembered text", row["content"]
        )
        if approved and text.strip():
            window.memory_controller.edit_approved(row["id"], text, True)
            window.refresh_memory()


def delete_memory(window: MainWindow) -> None:
    selected = window.memory_list.currentItem()
    if (
        selected
        and QMessageBox.question(window, "Delete memory", selected.text()) == QMessageBox.StandardButton.Yes
    ):
        row = selected.data(Qt.ItemDataRole.UserRole)
        window.memory_controller.delete_approved(row["id"], True)
        window.refresh_memory()


ACTIONS = (
    refresh_memory,
    add_memory,
    edit_memory,
    delete_memory,
)
