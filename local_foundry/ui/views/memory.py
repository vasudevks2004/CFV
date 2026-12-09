"""Focused native memory widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.views.common import button, label


class MemoryPage(QWidget):
    EXPORTED_FIELDS = ("memory_list", "memory_text")
    add_requested = Signal()
    edit_requested = Signal()
    delete_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_memory_controls()

    def _build_memory_controls(self) -> None:
        page = self
        layout = QVBoxLayout(page)
        layout.addWidget(label("Nothing remembered in secret.", "title"))
        layout.addWidget(
            label("Every memory is visible here. Chat never writes memory automatically.", "muted")
        )
        self.memory_list = QListWidget()
        layout.addWidget(self.memory_list, 1)
        self.memory_text = QPlainTextEdit()
        self.memory_text.setPlaceholderText("A preference or fact you want the assistant to remember…")
        self.memory_text.setMaximumHeight(130)
        layout.addWidget(self.memory_text)
        controls = QHBoxLayout()
        controls.addWidget(button("Approve & add", self.add_requested.emit, "primary"))
        controls.addWidget(button("Edit selected", self.edit_requested.emit))
        controls.addWidget(button("Delete selected", self.delete_requested.emit))
        layout.addLayout(controls)
