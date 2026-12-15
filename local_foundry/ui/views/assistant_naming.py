"""An optional, non-modal assistant name editor."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout

from local_foundry.ui.widgets import button, label


class AssistantNaming(QFrame):
    save_requested = Signal(str)
    dismissed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("assistCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(7)
        self.title = label("", "assistSubject")
        layout.addWidget(self.title)
        row = QHBoxLayout()
        self.editor = QLineEdit()
        self.editor.setAccessibleName("Assistant name")
        self.editor.setPlaceholderText("Assistant name")
        self.editor.returnPressed.connect(self._save)
        self.save = button("Save", self._save, "assistPrimary")
        self.save.setAccessibleName("Save assistant name")
        self.skip = button("Skip", self.dismiss)
        row.addWidget(self.editor, 1)
        row.addWidget(self.save)
        row.addWidget(self.skip)
        layout.addLayout(row)
        self.error = label("", "assistError")
        self.error.hide()
        layout.addWidget(self.error)
        self.hide()

    def edit(self, name: str, *, first: bool) -> None:
        self.title.setText("I’m Dot. What would you like to call me?" if first else "Rename your assistant")
        self.skip.setText("Skip" if first else "Cancel")
        self.skip.setAccessibleName("Skip naming for now" if first else "Cancel rename")
        self.editor.setPlaceholderText(name)
        self.editor.setText("" if first else name)
        self.error.hide()
        self.show()
        if not first:
            self.editor.setFocus()
            self.editor.selectAll()

    def _save(self) -> None:
        self.save_requested.emit(self.editor.text())

    def warn(self, message: str) -> None:
        self.error.setText(message)
        self.error.show()
        self.editor.setFocus()

    def dismiss(self) -> None:
        self.hide()
        self.editor.clear()
        self.dismissed.emit()
