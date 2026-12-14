"""Local answer-style controls. Choosing a suggestion only prepares a draft."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from local_foundry.answer_preferences import QUESTION_TEXT

STYLE_NAMES = {"concise": "Quick answer", "guided": "Step by step", "deep": "Detailed lesson"}
PREFERENCE_CHOICES = (
    ("Quick answer", "Quick answer"),
    ("Step by step", "Step by step with examples"),
    ("Detailed lesson", "Detailed lesson with visuals and practice"),
    ("Skip", "Skip and answer using the default style"),
)


def _text(value: str, muted: bool = False) -> QLabel:
    result = QLabel(value)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    if muted:
        result.setObjectName("muted")
    return result


class PreferenceQuestion(QFrame):
    chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("preferenceQuestion")
        self.setAccessibleName("Choose how to explain")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        self.heading = _text("How would you like me to explain this?")
        self.heading.setObjectName("componentTitle")
        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(self.heading, 1)
        self.copy_button = QPushButton("Copy")
        self.copy_button.setObjectName("componentQuiet")
        self.copy_button.setMinimumHeight(36)
        self.copy_button.setAccessibleName("Copy preference question")
        self.copy_button.setToolTip("Copy the full question and answer choices.")
        self.copy_button.clicked.connect(lambda: QApplication.clipboard().setText(QUESTION_TEXT))
        header.addWidget(self.copy_button)
        layout.addLayout(header)
        choices = QHBoxLayout()
        choices.setSpacing(6)
        for title, prompt in PREFERENCE_CHOICES:
            button = QPushButton(title)
            button.setObjectName("answerSkip" if title == "Skip" else "answerChoice")
            button.setMinimumHeight(36)
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            button.setToolTip("Prepare a reply without sending it or replacing an existing draft.")
            button.clicked.connect(lambda checked=False, value=prompt: self.chosen.emit(value))
            choices.addWidget(button)
        layout.addLayout(choices)
        self.hint = _text("Choose a reply, then press Send. Or type your preference.", True)
        layout.addWidget(self.hint)


class AnswerPreferencesDialog(QDialog):
    def __init__(self, profile: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("answerPreferences")
        self.setWindowTitle("How should naadan.ai answer?")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        layout.addWidget(_text("For this chat. Change these choices at any time.", True))
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self._create_choices(profile)
        form.addRow("Style", self.style_choice)
        form.addRow("Length", self.length)
        form.addRow("Experience", self.level)
        layout.addLayout(form)
        aids = QHBoxLayout()
        aids.setSpacing(18)
        aids.addWidget(self.examples)
        aids.addWidget(self.visuals)
        aids.addStretch(1)
        layout.addLayout(aids)
        layout.addWidget(self.for_new_chats)
        layout.addWidget(_text("Your message can always override these choices.", True))
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        controls.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        controls.button(QDialogButtonBox.StandardButton.Cancel).setObjectName("componentSecondary")
        for action in controls.buttons():
            action.setMinimumHeight(36)
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)
        self.style_choice.currentIndexChanged.connect(self._preset)

    def _create_choices(self, profile: dict) -> None:
        self.style_choice = QComboBox()
        for key, title in STYLE_NAMES.items():
            self.style_choice.addItem(title, key)
        self.length = QComboBox()
        for title, key in [("Short", "brief"), ("Balanced", "normal"), ("Thorough", "detailed")]:
            self.length.addItem(title, key)
        self.level = QComboBox()
        for title, key in [
            ("Beginner", "beginner"),
            ("Some experience", "general"),
            ("Advanced", "advanced"),
        ]:
            self.level.addItem(title, key)
        self.style_choice.setCurrentIndex(max(0, self.style_choice.findData(profile.get("style", "guided"))))
        self.length.setCurrentIndex(max(0, self.length.findData(profile.get("length", "normal"))))
        self.level.setCurrentIndex(max(0, self.level.findData(profile.get("level", "general"))))
        for field in (self.style_choice, self.length, self.level):
            field.setMinimumHeight(36)
        self.examples = QCheckBox("Include examples")
        self.examples.setToolTip("Use small examples when they help explain the answer.")
        self.examples.setChecked(profile.get("examples", True))
        self.visuals = QCheckBox("Show diagrams")
        self.visuals.setToolTip("Include a diagram when it makes an explanation clearer.")
        self.visuals.setChecked(profile.get("visuals", True))
        self.for_new_chats = QCheckBox("Use for new chats")
        self.for_new_chats.setToolTip("Existing chats keep their own preferences.")

    def _preset(self) -> None:
        style = self.style_choice.currentData()
        self.length.setCurrentIndex(
            self.length.findData({"concise": "brief", "guided": "normal", "deep": "detailed"}[style])
        )
        self.examples.setChecked(style != "concise")
        self.visuals.setChecked(style != "concise")

    def profile(self) -> dict:
        return {
            "style": self.style_choice.currentData(),
            "length": self.length.currentData(),
            "level": self.level.currentData(),
            "examples": self.examples.isChecked(),
            "visuals": self.visuals.isChecked(),
        }
