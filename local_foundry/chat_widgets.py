import math
import re

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextOption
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
        self.setObjectName("userMessage" if role == "user" else "assistantMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.text = text
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(7)
        top = QHBoxLayout()
        label = QLabel("You" if role == "user" else "naadan.ai" if role == "assistant" else role.title())
        label.setObjectName("messageRole")
        top.addWidget(label)
        top.addStretch()
        copy = QPushButton("Copy")
        copy.setObjectName("messageCopy")
        copy.setToolTip("Copy message")
        copy.setCursor(Qt.CursorShape.PointingHandCursor)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text))
        top.addWidget(copy)
        layout.addLayout(top)
        self.browser = QTextBrowser()
        self.browser.setObjectName("messageBody")
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        self.browser.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.browser.document().setDocumentMargin(0)
        self.browser.document().setDefaultStyleSheet(
            "p { margin: 0 0 12px; line-height: 145%; } "
            "h1 { font-size: 23px; } h2 { font-size: 20px; } h3 { font-size: 17px; } "
            "pre { padding: 14px; white-space: pre-wrap; } "
            "code { font-family: Consolas, monospace; font-size: 13px; } "
            "li { margin-bottom: 6px; }"
        )
        layout.addWidget(self.browser)
        self.code_buttons = QWidget()
        self.code_layout = QHBoxLayout(self.code_buttons)
        self.code_layout.setContentsMargins(0, 0, 0, 0)
        self.code_layout.setSpacing(6)
        layout.addWidget(self.code_buttons)
        self.code_buttons.hide()
        self.update_text(text)

    def update_text(self, text: str) -> None:
        self.text = text
        # QTextBrowser cannot execute JS. Raw model HTML and image downloads are disabled.
        rendered = MARKDOWN.render(text)
        rendered = re.sub(r"<img\b[^>]*>", "[image omitted]", rendered)
        self.browser.setHtml(rendered)
        self._size_browser()

    def _size_browser(self) -> None:
        # The outer conversation owns scrolling; each document gets its complete height.
        self.browser.document().setTextWidth(max(1, self.browser.viewport().width()))
        self.browser.setFixedHeight(max(24, math.ceil(self.browser.document().size().height()) + 2))

    def finish(self) -> None:
        while self.code_layout.count():
            item = self.code_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
        blocks = re.findall(r"```([^\n]*)\n(.*?)```", self.text, re.S)
        self.code_buttons.setVisible(bool(blocks))
        for number, (_, code) in enumerate(blocks, 1):
            button = QPushButton(f"Copy code {number}")
            button.setObjectName("messageCopy")
            button.clicked.connect(lambda checked=False, value=code: QApplication.clipboard().setText(value))
            self.code_layout.addWidget(button)
        self.code_layout.addStretch()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._size_browser()

    def showEvent(self, event):
        super().showEvent(event)
        self._size_browser()


class ToolCard(QFrame):
    def __init__(self, title: str, content: str) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        toggle = QPushButton("▸ " + title)
        toggle.setObjectName("ghost")
        toggle.setCheckable(True)
        body = QPlainTextEdit(content)
        body.setReadOnly(True)
        body.setMaximumHeight(240)
        body.hide()
        def expand(checked: bool) -> None:
            body.setVisible(checked)
            toggle.setText(("▾ " if checked else "▸ ") + title)
        toggle.toggled.connect(expand)
        layout.addWidget(toggle)
        layout.addWidget(body)


class Composer(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.submitted.emit()
            return
        super().keyPressEvent(event)
