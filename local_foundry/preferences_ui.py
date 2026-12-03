"""Local answer-style controls. Choosing a suggestion only prepares a draft."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QFrame, QGridLayout, QLabel, QPushButton, QVBoxLayout)


STYLE_NAMES = {'concise': 'Quick answer', 'guided': 'Step by step', 'deep': 'Detailed lesson'}
PREFERENCE_CHOICES = (
    ('Quick answer', 'Quick answer'),
    ('Step by step', 'Step by step with examples'),
    ('Detailed lesson', 'Detailed lesson with visuals and practice'),
    ('Skip', 'Skip and answer using the default style'),
)


def _text(value: str, muted: bool = False) -> QLabel:
    result = QLabel(value)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    if muted:
        result.setObjectName('muted')
    return result


class PreferenceQuestion(QFrame):
    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('setupCard')
        self.setAccessibleName('Choose how to explain')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addWidget(_text('Choose a style'))
        layout.addWidget(_text('Or type your preference. Press Send to continue.', True))
        choices = QGridLayout()
        for index, (title, prompt) in enumerate(PREFERENCE_CHOICES):
            button = QPushButton(title)
            button.setObjectName('ghost')
            button.setMinimumHeight(36)
            button.clicked.connect(lambda checked=False, value=prompt: self.chosen.emit(value))
            choices.addWidget(button, index // 2, index % 2)
        layout.addLayout(choices)


class AnswerPreferencesDialog(QDialog):
    def __init__(self, profile: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle('How should naadan.ai answer?')
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.addWidget(_text('Choose what works for this chat. You can change it at any time.'))
        layout.addWidget(_text('A specific instruction in your message always takes priority.', True))
        form = QFormLayout()
        self.style_choice = QComboBox()
        for key, title in STYLE_NAMES.items():
            self.style_choice.addItem(title, key)
        self.length = QComboBox()
        for title, key in [('Short', 'brief'), ('Balanced', 'normal'), ('Thorough', 'detailed')]:
            self.length.addItem(title, key)
        self.level = QComboBox()
        for title, key in [('Beginner', 'beginner'), ('Some experience', 'general'), ('Advanced', 'advanced')]:
            self.level.addItem(title, key)
        self.style_choice.setCurrentIndex(max(0, self.style_choice.findData(profile.get('style', 'guided'))))
        self.length.setCurrentIndex(max(0, self.length.findData(profile.get('length', 'normal'))))
        self.level.setCurrentIndex(max(0, self.level.findData(profile.get('level', 'general'))))
        self.examples = QCheckBox('Include examples when useful')
        self.examples.setChecked(profile.get('examples', True))
        self.visuals = QCheckBox('Show diagrams when helpful')
        self.visuals.setChecked(profile.get('visuals', True))
        self.for_new_chats = QCheckBox('Use for new chats')
        self.for_new_chats.setToolTip('Existing chats keep their own preferences.')
        form.addRow('Answer approach', self.style_choice)
        form.addRow('Length', self.length)
        form.addRow('Familiarity', self.level)
        form.addRow(self.examples)
        form.addRow(self.visuals)
        layout.addLayout(form)
        layout.addWidget(self.for_new_chats)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        controls.button(QDialogButtonBox.StandardButton.Save).setObjectName('primary')
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)
        self.style_choice.currentIndexChanged.connect(self._preset)

    def _preset(self):
        style = self.style_choice.currentData()
        self.length.setCurrentIndex(self.length.findData({'concise': 'brief', 'guided': 'normal', 'deep': 'detailed'}[style]))
        self.examples.setChecked(style != 'concise')
        self.visuals.setChecked(style != 'concise')

    def profile(self) -> dict:
        return {'style': self.style_choice.currentData(), 'length': self.length.currentData(),
                'level': self.level.currentData(), 'examples': self.examples.isChecked(),
                'visuals': self.visuals.isChecked()}
