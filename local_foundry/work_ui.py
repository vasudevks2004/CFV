"""Progress from actual workflow events, with an explicit saved-result action."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QListWidget, QPushButton, QVBoxLayout


class WorkStatusPanel(QFrame):
    open_result = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('setupCard')
        self.setAccessibleName('Work progress and saved result')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        self.description = QLabel('Plans, drafts and saves a result on this laptop.')
        self.description.setWordWrap(True)
        self.description.setObjectName('muted')
        layout.addWidget(self.description)
        self.summary = QLabel('Ready to plan and draft')
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.steps_toggle = QPushButton('Show steps')
        self.steps_toggle.setObjectName('ghost')
        self.steps_toggle.setCheckable(True)
        self.steps_toggle.hide()
        layout.addWidget(self.steps_toggle)
        self.steps = QListWidget()
        self.steps.setAccessibleName('Actual work steps')
        self.steps.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.steps.setMaximumHeight(116)
        self.steps.hide()
        self.steps_toggle.toggled.connect(self.steps.setVisible)
        self.steps_toggle.toggled.connect(lambda expanded: self.steps_toggle.setText(
            'Hide steps' if expanded else 'Show steps'))
        layout.addWidget(self.steps)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.result.setObjectName('muted')
        self.result.hide()
        layout.addWidget(self.result)
        self.open_button = QPushButton('Open result')
        self.open_button.setObjectName('primary')
        self.open_button.setEnabled(False)
        self.open_button.hide()
        self.open_button.clicked.connect(self.open_result.emit)
        layout.addWidget(self.open_button)
        self._steps: list[dict] = []

    def reset(self):
        self._steps = []
        self.steps.clear()
        self.steps.hide()
        self.steps_toggle.setChecked(False)
        self.steps_toggle.hide()
        self.summary.setText('Ready to plan and draft')
        self.set_result(None)

    def set_steps(self, values: list[dict]):
        self._steps = [dict(step) for step in values[:12]]
        self.steps.clear()
        names = {'working': 'In progress', 'queued': 'Not started', 'finished': 'Completed',
                 'failed': 'Failed', 'stopped': 'Stopped'}
        for step in self._steps:
            self.steps.addItem(f"{names.get(step['state'], 'Not started')} · {step['title']}")
        current = next((step['title'] for step in self._steps if step['state'] == 'working'), None)
        self.summary.setText('Current step: ' + current if current else
                             'Steps completed' if self._steps and all(step['state'] == 'finished' for step in self._steps)
                             else 'Work progress')
        self.steps_toggle.setVisible(bool(self._steps))
        self.steps.setVisible(bool(self._steps) and self.steps_toggle.isChecked())

    def finish(self, state: str):
        for step in self._steps:
            if step['state'] == 'working':
                step['state'] = state
        self.set_steps(self._steps)
        if state in {'failed', 'stopped'}:
            self.summary.setText('Work failed. Unfinished steps were not completed.' if state == 'failed'
                                 else 'Work stopped. Unfinished steps were not completed.')

    def set_result(self, relative: str | None):
        self.result.setText('Saved on this laptop · result.md' if relative else '')
        self.result.setToolTip(relative or '')
        self.result.setVisible(bool(relative))
        self.open_button.setEnabled(bool(relative))
        self.open_button.setVisible(bool(relative))
