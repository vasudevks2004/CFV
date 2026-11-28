from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QPlainTextEdit, QPushButton,
                               QTextBrowser, QVBoxLayout, QHBoxLayout, QWidget, QSizePolicy)


def highlighted(source: str, language: str, attrs: str = "") -> str:
    try:
        lexer = get_lexer_by_name(language or "text")
    except ClassNotFound:
        lexer = get_lexer_by_name("text")
    return highlight(source, lexer, HtmlFormatter(noclasses=True, style="native"))


MARKDOWN = MarkdownIt("commonmark", {"html": False, "highlight": highlighted})


class ChatMessage(QFrame):
    def __init__(self, role: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.text = text
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        label = QLabel(role.upper())
        label.setObjectName("muted")
        top.addWidget(label)
        top.addStretch()
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text))
        top.addWidget(copy)
        layout.addLayout(top)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.browser.setStyleSheet("QTextBrowser { border: none; background: transparent; }")
        layout.addWidget(self.browser)
        self.code_buttons = QWidget()
        self.code_layout = QHBoxLayout(self.code_buttons)
        self.code_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.code_buttons)
        self.code_buttons.hide()
        self.update_text(text)

    def update_text(self, text: str) -> None:
        self.text = text
        # QTextBrowser cannot execute JS. Raw model HTML and image downloads are disabled.
        rendered = MARKDOWN.render(text)
        import re
        rendered = re.sub(r"<img\b[^>]*>", "[image omitted]", rendered)
        self.browser.setHtml(rendered)
        self.browser.document().setTextWidth(max(200, self.width() - 48))
        self.browser.setFixedHeight(max(50, int(self.browser.document().size().height()) + 15))

    def finish(self) -> None:
        import re
        blocks = re.findall(r"```([^\n]*)\n(.*?)```", self.text, re.S)
        self.code_buttons.setVisible(bool(blocks))
        for number, (_, code) in enumerate(blocks, 1):
            button = QPushButton(f"Copy code {number}")
            button.clicked.connect(lambda checked=False, value=code: QApplication.clipboard().setText(value))
            self.code_layout.addWidget(button)
        self.code_layout.addStretch()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_text(self.text)


class ToolCard(QFrame):
    def __init__(self, title: str, content: str) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        toggle = QPushButton("▸ " + title)
        toggle.setCheckable(True)
        body = QPlainTextEdit(content)
        body.setReadOnly(True)
        body.setMaximumHeight(240)
        body.hide()
        toggle.toggled.connect(body.setVisible)
        layout.addWidget(toggle)
        layout.addWidget(body)


class Composer(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.submitted.emit()
            return
        super().keyPressEvent(event)
