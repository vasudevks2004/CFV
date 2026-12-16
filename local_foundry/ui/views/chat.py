"""Focused native chat widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from local_foundry import preview
from local_foundry.chat_widgets import Composer
from local_foundry.config import CANDIDATES, Config
from local_foundry.preferences_ui import PreferenceQuestion
from local_foundry.ui.home_dashboard import make_greeting
from local_foundry.ui.transcript import TranscriptScroll
from local_foundry.ui.views.common import button, label
from local_foundry.work_ui import WorkStatusPanel

_WIDE_HOME = 760
_WIDE_COLUMNS = 4


class ChatPage(QWidget):
    EXPORTED_FIELDS = (
        "answer_style_button",
        "call_button",
        "chat_mode_button",
        "chat_scroll",
        "composer",
        "composer_card",
        "composer_options",
        "conversation_stack",
        "empty_state",
        "messages_layout",
        "messages_widget",
        "mode",
        "model",
        "model_status",
        "preference_question",
        "send_button",
        "study_followups",
        "suggestion_buttons",
        "use_memory",
        "work_card",
        "work_explanation",
        "work_mode_button",
        "work_progress",
    )
    send_requested = Signal()
    suggestion_requested = Signal(str, str)
    followup_requested = Signal(str)
    preferences_requested = Signal()
    result_requested = Signal()
    model_changed = Signal(str)
    mode_changed = Signal(str)
    refresh_models_requested = Signal()

    def __init__(self, config: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._main_home = not preview.active()
        empty_layout, greeting, layout, page, suggestions, welcome = self._welcome_layout()
        message_row, message_shell = self._welcome_and_history(empty_layout, greeting, suggestions, welcome)
        compose_layout, compose_row, composer_column, study_row = self._history_and_work_support(
            layout, message_row, message_shell
        )
        self._followup_controls(compose_layout, study_row)
        compose, options = self._message_editor(page)
        extra_options = self._optional_controls(options)
        self._model_and_send_controls(
            compose, compose_layout, compose_row, composer_column, extra_options, layout, options
        )

    def _welcome_layout(
        self,
    ) -> tuple[QVBoxLayout, QVBoxLayout, QVBoxLayout, ChatPage, QHBoxLayout | QGridLayout, QWidget]:
        page = self
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        self.conversation_stack = QStackedWidget()
        self.empty_state = QWidget()
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(0, 0, 0, 32)
        empty_layout.addStretch(1 if self._main_home else 3)
        welcome = QWidget()
        welcome.setMinimumWidth(510)
        welcome.setMaximumWidth(980 if self._main_home else 780)
        greeting = QVBoxLayout(welcome)
        greeting.setContentsMargins(0, 0, 0, 8)
        greeting.setSpacing(14)
        if self._main_home:
            self.empty_state.setObjectName("mainHome")
            self.home_welcome = greeting
            self._welcome_widget = welcome
            self._home_greeting = make_greeting()
            greeting.addWidget(self._home_greeting)
        else:
            greeting.addWidget(label("What can I help with?", "welcomeTitle"))

        subtitle = label(
            "Everything stays on your device." if self._main_home
            else "Ask a question, or switch to Work to make a plan and create a draft.",
            "welcomeSubtitle",
        )
        if self._main_home:
            subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        greeting.addWidget(subtitle)
        greeting.addSpacing(12)
        suggestions = QGridLayout() if self._main_home else QHBoxLayout()
        if self._main_home:
            self._home_chips = suggestions
            self._chip_columns = 0
        suggestions.setSpacing(10)
        self.suggestion_buttons: list[QPushButton] = []
        return empty_layout, greeting, layout, page, suggestions, welcome

    def _welcome_and_history(
        self, empty_layout: QVBoxLayout, greeting: QVBoxLayout,
        suggestions: QHBoxLayout | QGridLayout, welcome: QWidget
    ) -> tuple[QHBoxLayout, QWidget]:
        choices = [
            ("Write a draft", "Help me write a clear draft about ", "Work · Plan & draft"),
            ("Learn a concept", "Explain this step by step, with a simple example and practice: ", "Chat"),
            ("Make a plan", "Make a practical plan for ", "Work · Plan & draft"),
        ]
        if self._main_home:
            choices = [
                ("Explain this codebase", "Explain this codebase. Ask me for the relevant files: ", "Chat"),
                ("Write a Python script", "Help me write a Python script that ", "Chat"),
                ("Summarize a PDF", "Summarize this PDF excerpt. I’ll paste the text here: ", "Chat"),
                ("Debug an error", "Help me debug this error. Here is the trace and relevant code: ", "Chat"),
            ]
        for index, (title, prompt, mode) in enumerate(choices):
            suggestion = button(
                title,
                lambda checked=False, value=prompt, selected=mode: self.suggestion_requested.emit(
                    value, selected
                ),
                "suggestion",
            )
            self.suggestion_buttons.append(suggestion)
            if isinstance(suggestions, QGridLayout):
                suggestions.addWidget(suggestion, index // 2, index % 2)
            else:
                suggestions.addWidget(suggestion)
        if self._main_home:
            chips = QWidget()
            chips.setMaximumWidth(760)
            chips.setLayout(suggestions)
            greeting.addWidget(chips, alignment=Qt.AlignmentFlag.AlignHCenter)
        else:
            greeting.addLayout(suggestions)
        empty_layout.addWidget(welcome, alignment=Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1 if self._main_home else 4)
        self.conversation_stack.addWidget(self.empty_state)
        self.chat_scroll = TranscriptScroll()
        self.chat_scroll.setAccessibleName("Chat messages")
        message_shell = QWidget()
        message_row = QHBoxLayout(message_shell)
        message_row.setContentsMargins(0, 0, 0, 0)
        message_row.addStretch()
        self.messages_widget = QWidget()
        self.messages_widget.setMaximumWidth(820)
        self.messages_layout = QVBoxLayout(self.messages_widget)
        self.messages_layout.setContentsMargins(0, 12, 0, 24)
        self.messages_layout.setSpacing(18)
        self.messages_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        message_row.addWidget(self.messages_widget, 1)
        return message_row, message_shell

    def _history_and_work_support(
        self, layout: QVBoxLayout, message_row: QHBoxLayout, message_shell: QWidget
    ) -> tuple[QVBoxLayout, QHBoxLayout, QWidget, QHBoxLayout]:
        message_row.addStretch()
        self.chat_scroll.setWidget(message_shell)
        self.conversation_stack.addWidget(self.chat_scroll)
        layout.addWidget(self.conversation_stack, 1)
        compose_row = QHBoxLayout()
        compose_row.setContentsMargins(0, 0, 0, 0)
        compose_row.addStretch()
        composer_column = QWidget()
        composer_column.setMaximumWidth(820)
        compose_layout = QVBoxLayout(composer_column)
        compose_layout.setContentsMargins(0, 0, 0, 0)
        compose_layout.setSpacing(6)
        self.work_card = WorkStatusPanel()
        self.work_card.open_result.connect(self.result_requested.emit)
        self.work_card.hide()
        self.work_progress = self.work_card.summary
        compose_layout.addWidget(self.work_card)
        self.work_explanation = self.work_card.description
        self.work_explanation.setText("Work makes a plan, writes a draft and saves a result on this laptop.")
        self.work_explanation.hide()
        self.study_followups = QWidget()
        study_row = QHBoxLayout(self.study_followups)
        study_row.setContentsMargins(0, 0, 0, 0)
        return compose_layout, compose_row, composer_column, study_row

    def _followup_controls(self, compose_layout: QVBoxLayout, study_row: QHBoxLayout) -> None:
        for title, draft in [
            ("Explain simply", "Explain the last concept more simply, with one everyday example."),
            (
                "Show example",
                (
                    "Show a small complete example of the last concept and explain "
                    "each line and why it is needed."
                ),
            ),
            (
                "Show visually",
                "Explain the last concept with a visual flow diagram and a short explanation of each step.",
            ),
            (
                "Quiz me",
                (
                    "Quiz me on the last concept, one question at a time. Wait for my "
                    "answer before revealing the solution."
                ),
            ),
        ]:
            study_row.addWidget(
                button(title, lambda checked=False, value=draft: self.followup_requested.emit(value), "ghost")
            )
        study_row.addStretch()
        self.study_followups.hide()
        compose_layout.addWidget(self.study_followups)
        self.preference_question = PreferenceQuestion()
        self.preference_question.chosen.connect(self.followup_requested.emit)
        self.preference_question.hide()

    def _message_editor(self, page: ChatPage) -> tuple[QVBoxLayout, QHBoxLayout]:
        self.preference_question.setParent(self.messages_widget)
        self.chat_mode_button = button("Chat", lambda: self.mode.setCurrentText("Chat"), "modeButton")
        self.work_mode_button = button(
            "Work", lambda: self.mode.setCurrentText("Work · Plan & draft"), "modeButton"
        )
        self.chat_mode_button.setParent(page)
        self.work_mode_button.setParent(page)
        self.chat_mode_button.hide()
        self.work_mode_button.hide()
        self.chat_mode_button.setCheckable(True)
        self.work_mode_button.setCheckable(True)
        self.chat_mode_button.setChecked(True)
        self.answer_style_button = button(
            "Answer style: Step by step", self.preferences_requested.emit, "secondaryCompact"
        )
        self.answer_style_button.setAccessibleName("Answer style settings")
        self.composer_card = QFrame()
        self.composer_card.setObjectName("composerCard")
        compose = QVBoxLayout(self.composer_card)
        compose.setContentsMargins(12, 8, 12, 8)
        compose.setSpacing(4)
        self.composer = Composer()
        self.composer.setObjectName("composerEditor")
        self.composer.setAccessibleName("Message")
        self.composer.setPlaceholderText(
            "Ask anything or describe a coding task…" if self._main_home else "Message naadan.ai…"
        )
        self.composer.setToolTip("Enter to send · Shift+Enter for a new line")
        self.composer.submitted.connect(self.send_requested.emit)
        compose.addWidget(self.composer)
        options = QHBoxLayout()
        options.setSpacing(10)
        return compose, options

    def _optional_controls(self, options: QHBoxLayout) -> QHBoxLayout:
        self.mode = QComboBox()
        self.mode.addItems(
            ["Chat", "Work · Plan & draft", "Project tools", "Build portfolio", "Explain visually", "Code"]
        )
        self.mode.currentTextChanged.connect(self.mode_changed.emit)
        self.mode.setAccessibleName("Task mode")
        self.mode.setToolTip("Choose how to work with your request")
        self.mode.setMinimumContentsLength(12)
        self.mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mode.hide()
        self.composer_options = QWidget()
        self.composer_options.setObjectName("composerOptions")
        extra_options = QHBoxLayout(self.composer_options)
        extra_options.setContentsMargins(0, 4, 0, 0)
        extra_options.addWidget(self.mode)
        self.composer_options.hide()
        advanced_tools = button("Options", self.toggle_composer_options, "secondaryCompact")
        self._advanced_tools = advanced_tools
        advanced_tools.setAccessibleName("Chat options")
        advanced_tools.setToolTip("Choose a local model, approved memory or project tools")
        options.addWidget(self.answer_style_button)
        options.addWidget(advanced_tools)
        self.use_memory = QCheckBox("Use memory")
        self.use_memory.setToolTip("Include only the memory you have approved")
        extra_options.addWidget(self.use_memory)
        options.addStretch()
        self.model = QComboBox()
        self.model.addItems(CANDIDATES)
        self.model.setCurrentText(self._config.model)
        self.model.setAccessibleName("Local model")
        self.model.setMinimumWidth(130)
        return extra_options

    def _model_and_send_controls(
        self,
        compose: QVBoxLayout,
        compose_layout: QVBoxLayout,
        compose_row: QHBoxLayout,
        composer_column: QWidget,
        extra_options: QHBoxLayout,
        layout: QVBoxLayout,
        options: QHBoxLayout,
    ) -> None:
        self.model.currentTextChanged.connect(self.model_changed.emit)
        extra_options.addStretch()
        extra_options.addWidget(self.model)
        extra_options.addWidget(button("Refresh", self.refresh_models_requested.emit, "secondaryCompact"))
        self.call_button = QPushButton("Call")
        self.call_button.setObjectName("secondaryCompact")
        self.call_button.setMinimumHeight(36)
        self.call_button.setAccessibleName("Call Naadan")
        self.call_button.setToolTip("Talk to Naadan with offline Windows speech")
        options.addWidget(self.call_button)
        self.send_button = button("↑", self.send_requested.emit, "sendButton")
        self.send_button.setFixedSize(36, 36)
        self.send_button.setAccessibleName("Send message")
        self.send_button.setToolTip("Send message · Enter")
        options.addWidget(self.send_button)
        compose.addLayout(options)
        compose.addWidget(self.composer_options)
        compose_layout.addWidget(self.composer_card)
        hint = QHBoxLayout()
        self.model_status = label("Checking local Ollama…", "composerHint")
        hint.addWidget(self.model_status, 1)
        compose_layout.addLayout(hint)
        compose_row.addWidget(composer_column, 1)
        compose_row.addStretch()
        layout.addLayout(compose_row)
        if self._main_home:
            self._init_home_toolbar(options)
            self._home_compose = (compose_row, composer_column)
            self.conversation_stack.currentChanged.connect(self._place_composer)
            self.mode.currentTextChanged.connect(self._place_composer)
            self._place_composer()
            self._size_home()

    def _init_home_toolbar(self, options: QHBoxLayout) -> None:
        self._home_segment = QFrame()
        self._home_segment.setObjectName("homeModeSegment")
        segment = QHBoxLayout(self._home_segment)
        segment.setContentsMargins(2, 2, 2, 2)
        segment.setSpacing(0)
        self._home_chat_mode = button("Chat", lambda: self.mode.setCurrentIndex(0), "homeMode")
        self._home_code_mode = button("Code", lambda: self.mode.setCurrentText("Code"), "homeMode")
        self._home_chat_mode.setToolTip("Ask a question in regular Chat")
        self._home_code_mode.setToolTip("Build a local website or source project")
        for choice in (self._home_chat_mode, self._home_code_mode):
            choice.setCheckable(True)
            segment.addWidget(choice)
        self._home_model_tag = label("", "homeModelTag")
        self._toolbar = options
        options.insertWidget(2, self._home_segment)
        options.insertWidget(5, self._home_model_tag)

    def update_home_model(self, name: str) -> None:
        if self._main_home:
            self._home_model_tag.setText(name)
            self._home_model_tag.setVisible(bool(name) and self.is_home())

    def is_home(self) -> bool:
        empty = self.conversation_stack.currentWidget() is self.empty_state
        return empty and (self.mode.currentIndex() in (0, 1) or self.mode.currentText() == "Code")

    def _place_composer(self) -> None:
        row, column = self._home_compose
        at_home = self.is_home()
        self._home_segment.setVisible(self.mode.currentText() in {"Chat", "Code"})
        self._home_chat_mode.setChecked(self.mode.currentIndex() == 0)
        self._home_code_mode.setChecked(self.mode.currentText() == "Code")
        self._home_model_tag.setVisible(at_home and bool(self._home_model_tag.text()))
        desired = 0 if at_home else self._toolbar.indexOf(self.send_button) - 1
        if self._toolbar.indexOf(self.call_button) != desired:
            self._toolbar.removeWidget(self.call_button)
            if at_home:
                self._toolbar.insertWidget(0, self.call_button)
            else:
                self._toolbar.insertWidget(self._toolbar.indexOf(self.send_button), self.call_button)
        self.composer_card.setMinimumHeight(124 if at_home else 0)
        self.model_status.setVisible(not at_home)
        self._advanced_tools.setVisible(not at_home)
        self.answer_style_button.setVisible(not at_home and self.mode.currentIndex() == 0)
        if at_home:
            self.composer_options.hide()
            self.mode.hide()
        target = self.home_welcome if at_home else row
        if target.indexOf(column) >= 0:
            return
        old = row if at_home else self.home_welcome
        old.removeWidget(column)
        if at_home:
            column.setFixedWidth(self._home_prompt_width())
            target.insertWidget(3, column, alignment=Qt.AlignmentFlag.AlignHCenter)
        else:
            column.setMinimumWidth(0)
            column.setMaximumWidth(820)
            target.insertWidget(1, column, 1)
        column.show()

    def _home_prompt_width(self) -> int:
        return min(760, max(360, self.width() - 64))

    def _size_home(self) -> None:
        available = min(980, max(510, self.width() - 64))
        self._welcome_widget.setFixedWidth(available)
        columns = _WIDE_COLUMNS if available >= _WIDE_HOME else 2
        if columns != self._chip_columns:
            self._chip_columns = columns
            for index, chip in enumerate(self.suggestion_buttons):
                self._home_chips.removeWidget(chip)
                self._home_chips.addWidget(chip, index // columns, index % columns)
        self._home_greeting.setStyleSheet("" if columns == _WIDE_COLUMNS else "font-size:36px;")
        if hasattr(self, "_home_compose"):
            _, column = self._home_compose
            if self.home_welcome.indexOf(column) >= 0:
                column.setFixedWidth(self._home_prompt_width())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._main_home and hasattr(self, "_home_compose"):
            self._size_home()

    def toggle_composer_options(self) -> None:
        expanded = not self.composer_options.isVisible()
        self.composer_options.setVisible(expanded)
        self.mode.setVisible(expanded)
