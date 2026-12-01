import math
import re
from html import escape

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QPlainTextEdit, QPushButton,
                               QTextBrowser, QVBoxLayout, QHBoxLayout, QGridLayout, QWidget, QSizePolicy)


def highlighted(source: str, language: str, attrs: str = "") -> str:
    try:
        lexer = get_lexer_by_name(language or "text")
    except ClassNotFound:
        lexer = get_lexer_by_name("text")
    content = highlight(source, lexer, HtmlFormatter(noclasses=True, style="native", nowrap=True))
    language_label = escape((language.strip() or "Code")[:32])
    # QTextDocument supports table cell padding reliably. Keeping the fence as
    # one complete table also avoids Markdown's nested pre/div wrappers.
    return ("<table width='100%' cellspacing='0' cellpadding='12' "
            "style='background-color:#171717;color:#ededed;'><tr><td>"
            f"<span style='font-size:11px;color:#aaaaaa;'>{language_label}</span>"
            "<pre style='margin-top:8px;margin-bottom:0;white-space:pre-wrap;'>"
            f"{content}</pre></td></tr></table>")


MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable('table')


def _render_fence(renderer, tokens, index, options, env) -> str:
    token = tokens[index]
    info = token.info.strip().split(maxsplit=1)
    return highlighted(token.content, info[0] if info else "")


MARKDOWN.add_render_rule("fence", _render_fence)


class _MessageBrowser(QTextBrowser):
    width_changed = Signal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.width_changed.emit()


class ChatMessage(QFrame):
    def __init__(self, role: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("userMessage" if role == "user" else "assistantMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._is_user = role == "user"
        self.text = text
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        if self._is_user:
            row.addStretch(1)
        self.surface = QFrame()
        self.surface.setObjectName("messageSurface")
        self.surface.setProperty("user", self._is_user)
        self.surface.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        row.addWidget(self.surface, 4 if self._is_user else 1)
        layout = QVBoxLayout(self.surface)
        layout.setContentsMargins(16 if self._is_user else 2, 12, 16 if self._is_user else 2, 12)
        layout.setSpacing(8)
        top = QHBoxLayout()
        label = QLabel("You" if role == "user" else "naadan.ai" if role == "assistant" else role.title())
        label.setObjectName("messageRole")
        top.addWidget(label)
        top.addStretch()
        copy = QPushButton("Copy")
        copy.setObjectName("messageCopy")
        copy.setToolTip("Copy message")
        copy.setAccessibleName("Copy your message" if self._is_user else "Copy response")
        copy.setCursor(Qt.CursorShape.PointingHandCursor)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text))
        top.addWidget(copy)
        layout.addLayout(top)
        self.browser = _MessageBrowser()
        self.browser.width_changed.connect(self._size_browser)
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
            "h1 { font-size: 23px; margin-top:16px; margin-bottom:10px; } "
            "h2 { font-size: 20px; margin-top:16px; margin-bottom:9px; } "
            "h3 { font-size: 17px; margin-top:12px; margin-bottom:8px; } "
            "pre { white-space: pre-wrap; font-family:'JetBrains Mono',Consolas,monospace; font-size:13px; } "
            "code { font-family:'JetBrains Mono',Consolas,monospace; font-size:13px; } "
            "li { margin-bottom:6px; } table { margin-top:8px; margin-bottom:12px; }"
        )
        layout.addWidget(self.browser)
        self.code_buttons = QWidget()
        self.code_layout = QGridLayout(self.code_buttons)
        self.code_layout.setContentsMargins(0, 0, 0, 0)
        self.code_layout.setSpacing(6)
        self.code_layout.setColumnStretch(3, 1)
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
        height = max(24, math.ceil(self.browser.document().size().height()) + 3)
        if self.browser.height() != height:
            self.browser.setFixedHeight(height)

    def finish(self) -> None:
        while self.code_layout.count():
            item = self.code_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
        blocks = [token.content for token in MARKDOWN.parse(self.text) if token.type == "fence"]
        self.code_buttons.setVisible(bool(blocks))
        for number, code in enumerate(blocks, 1):
            button = QPushButton(f"Copy code {number}")
            button.setObjectName("messageCopy")
            button.setToolTip(f"Copy code block {number}")
            button.clicked.connect(lambda checked=False, value=code: QApplication.clipboard().setText(value))
            self.code_layout.addWidget(button, (number - 1) // 3, (number - 1) % 3,
                                       Qt.AlignmentFlag.AlignLeft)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._is_user:
            self.surface.setMaximumWidth(max(200, min(680, int(self.width() * 0.82))))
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
        display_title = {"tool": "Action", "tool result": "Result"}.get(title, title)
        toggle = QPushButton("▸ " + display_title)
        toggle.setObjectName("ghost")
        toggle.setCheckable(True)
        body = QPlainTextEdit(content)
        body.setReadOnly(True)
        body.setMaximumHeight(240)
        body.hide()
        def expand(checked: bool) -> None:
            body.setVisible(checked)
            toggle.setText(("▾ " if checked else "▸ ") + display_title)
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
