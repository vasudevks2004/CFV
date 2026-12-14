"""Focused native workspace widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.views.common import button, label


class WorkspacePage(QWidget):
    EXPORTED_FIELDS = (
        "diff",
        "errors",
        "files",
        "logs",
        "preview_image",
        "preview_url",
        "project",
        "spec_output",
        "tests_output",
        "work_plan",
        "workspace_tabs",
    )
    build_requested = Signal()
    diagram_requested = Signal()
    preview_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = self._build_request_controls()
        self._build_output_tabs(layout)

    def _build_request_controls(self) -> QVBoxLayout:
        page = self
        layout = QVBoxLayout(page)
        layout.addWidget(label("From request to checked result.", "title"))
        layout.addWidget(
            label("Static HTML / CSS / JavaScript · local preview · four repair rounds maximum", "muted")
        )
        form = QHBoxLayout()
        self.project = QLineEdit("portfolio")
        form.addWidget(label("New folder inside projects/"))
        form.addWidget(self.project, 1)
        form.addWidget(button("Build from chat request", self.build_requested.emit, "primary"))
        form.addWidget(button("Local diagram editor", self.diagram_requested.emit))
        layout.addLayout(form)
        self.workspace_tabs = QTabWidget()
        self.work_plan = QPlainTextEdit()
        self.work_plan.setReadOnly(True)
        self.work_plan.setPlaceholderText(
            "Work creates a plan, writes each step, and saves the result on your laptop."
        )
        self.workspace_tabs.addTab(self.work_plan, "Plan")
        self.logs = QPlainTextEdit()
        self.tests_output = QPlainTextEdit()
        self.diff = QPlainTextEdit()
        self.errors = QPlainTextEdit()
        self.spec_output = QPlainTextEdit()
        self.files = QListWidget()
        return layout

    def _build_output_tabs(self, layout: QVBoxLayout) -> None:
        for name, widget in [
            ("Activity", self.logs),
            ("Files", self.files),
            ("Diff", self.diff),
            ("Checks", self.tests_output),
            ("Errors", self.errors),
            ("Spec", self.spec_output),
        ]:
            if isinstance(widget, QPlainTextEdit):
                widget.setReadOnly(True)
                widget.setStyleSheet("font-family: 'JetBrains Mono';")
            self.workspace_tabs.addTab(widget, name)
        preview_page = QWidget()
        preview_layout = QVBoxLayout(preview_page)
        self.preview_url = QLineEdit()
        self.preview_url.setReadOnly(True)
        preview_layout.addWidget(self.preview_url)
        preview_layout.addWidget(button("Open local preview", self.preview_requested.emit))
        self.preview_image = QLabel("A real browser screenshot appears after the checks run.")
        self.preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_layout.addWidget(self.preview_image, 1)
        self.workspace_tabs.addTab(preview_page, "Preview")
        layout.addWidget(self.workspace_tabs, 1)
