"""Progress from actual workflow events, with an explicit saved-result action."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class WorkStatusPanel(QFrame):
    open_result = Signal()

    def _create_details(self, layout: QVBoxLayout) -> None:
        self.details = QWidget()
        details_layout = QVBoxLayout(self.details)
        details_layout.setContentsMargins(0, 2, 0, 0)
        details_layout.setSpacing(6)
        self.steps = QListWidget()
        self.steps.setAccessibleName("Actual work steps")
        self.steps.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.steps.setMaximumHeight(116)
        self.steps.hide()
        details_layout.addWidget(self.steps)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.result.setObjectName("muted")
        self.result.hide()
        details_layout.addWidget(self.result)
        self.details.hide()
        layout.addWidget(self.details)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("workStatus")
        self.setAccessibleName("Work progress and saved result")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)
        self.description = QLabel("Plans, drafts and saves a result on this laptop.")
        self.description.setWordWrap(True)
        self.description.setObjectName("muted")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.summary = QLabel("Ready to plan and draft")
        self.summary.setObjectName("workSummary")
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(self.summary, 1)
        self.saved_badge = QLabel("Saved")
        self.saved_badge.setObjectName("workSaved")
        self.saved_badge.setAccessibleName("Result saved on this laptop")
        self.saved_badge.hide()
        row.addWidget(self.saved_badge)
        self.steps_toggle = QPushButton("Show steps")
        self.steps_toggle.setObjectName("componentSecondary")
        self.steps_toggle.setMinimumHeight(36)
        self.steps_toggle.setCheckable(True)
        self.steps_toggle.hide()
        row.addWidget(self.steps_toggle)
        self.open_button = QPushButton("Open result")
        self.open_button.setObjectName("primary")
        self.open_button.setMinimumHeight(36)
        self.open_button.setEnabled(False)
        self.open_button.hide()
        self.open_button.clicked.connect(self.open_result.emit)
        row.addWidget(self.open_button)
        layout.addLayout(row)
        layout.addWidget(self.description)
        self._create_details(layout)
        self.steps_toggle.toggled.connect(self._show_details)
        self._steps: list[dict] = []
        self._saved_relative: str | None = None

    def _show_details(self, expanded: bool) -> None:
        self.steps_toggle.setText("Hide steps" if expanded else "Show steps")
        self.steps.setVisible(expanded and bool(self._steps))
        self.details.setVisible(expanded and bool(self._steps or self._saved_relative))

    def reset(self) -> None:
        self._steps = []
        self.steps.clear()
        self.steps.hide()
        self.steps_toggle.setChecked(False)
        self.steps_toggle.hide()
        self.description.show()
        self.summary.setText("Ready to plan and draft")
        self.set_result(None)

    def set_steps(self, values: list[dict]) -> None:
        self._steps = [dict(step) for step in values[:12]]
        self.steps.clear()
        names = {
            "working": "In progress",
            "queued": "Not started",
            "finished": "Completed",
            "failed": "Failed",
            "stopped": "Stopped",
        }
        for step in self._steps:
            self.steps.addItem(f"{names.get(step['state'], 'Not started')} · {step['title']}")
        current = next((step["title"] for step in self._steps if step["state"] == "working"), None)
        self.summary.setText(
            "Current step: " + current
            if current
            else "Steps completed"
            if self._steps and all(step["state"] == "finished" for step in self._steps)
            else "Work progress"
        )
        self.steps_toggle.setVisible(bool(self._steps))
        self.description.setVisible(not self._steps and (not self._saved_relative))
        self._show_details(self.steps_toggle.isChecked())

    def finish(self, state: str) -> None:
        for step in self._steps:
            if step["state"] == "working":
                step["state"] = state
        self.set_steps(self._steps)
        if state in {"failed", "stopped"}:
            self.summary.setText(
                "Work failed. Unfinished steps were not completed."
                if state == "failed"
                else "Work stopped. Unfinished steps were not completed."
            )

    def set_result(self, relative: str | None) -> None:
        if relative and relative != self._saved_relative:
            self.steps_toggle.setChecked(False)
        self._saved_relative = relative
        self.result.setText("Saved on this laptop · result.md" if relative else "")
        self.result.setToolTip(relative or "")
        self.result.setVisible(bool(relative))
        self.saved_badge.setVisible(bool(relative))
        self.saved_badge.setToolTip(relative or "")
        self.description.setVisible(not self._steps and (not relative))
        self.open_button.setEnabled(bool(relative))
        self.open_button.setVisible(bool(relative))
        self.open_button.setToolTip("Open the saved result.md file" if relative else "")
        self._show_details(self.steps_toggle.isChecked())
