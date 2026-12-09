"""Focused native recipes widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.views.common import button, label


class RecipesPage(QWidget):
    EXPORTED_FIELDS = ("auto_recipe", "recipe_editor", "recipe_list", "recipe_minutes", "recipe_name")
    save_requested = Signal()
    run_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        controls, layout = self._build_recipe_editor()
        self._build_recipe_actions(controls, layout)

    def _build_recipe_editor(self) -> tuple[QHBoxLayout, QVBoxLayout]:
        page = self
        layout = QVBoxLayout(page)
        layout.addWidget(label("A repeatable path through your work.", "title"))
        layout.addWidget(
            label(
                (
                    "Local recipes only. Schedules run while the app is open. Choose "
                    "notification or automatic execution."
                ),
                "muted",
            )
        )
        self.recipe_list = QListWidget()
        layout.addWidget(self.recipe_list)
        self.recipe_name = QLineEdit()
        self.recipe_name.setPlaceholderText("Recipe name")
        layout.addWidget(self.recipe_name)
        self.recipe_editor = QPlainTextEdit(
            '[\n  {"action":"chat","prompt":"Write a short project checklist"}\n]'
        )
        layout.addWidget(self.recipe_editor)
        controls = QHBoxLayout()
        self.recipe_minutes = QSpinBox()
        self.recipe_minutes.setRange(0, 525600)
        self.recipe_minutes.setSuffix(" minutes (0 = manual)")
        controls.addWidget(self.recipe_minutes)
        self.auto_recipe = QCheckBox("Authorize automatic local execution")
        controls.addWidget(self.auto_recipe)
        controls.addWidget(button("Save recipe", self.save_requested.emit))
        controls.addWidget(button("Run selected steps", self.run_requested.emit, "primary"))
        return controls, layout

    def _build_recipe_actions(self, controls: QHBoxLayout, layout: QVBoxLayout) -> None:
        layout.addLayout(controls)
