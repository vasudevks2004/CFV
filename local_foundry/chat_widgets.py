import json
import math
import re
from collections.abc import Sequence
from html import escape

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound
from PySide6.QtCore import QSizeF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QResizeEvent, QShowEvent, QTextCursor, QTextOption, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from local_foundry.lesson_visual_widgets import LessonVisual
from local_foundry.lesson_visuals import parse_visual
from local_foundry.theme import TOKENS
from local_foundry.ui.read_aloud import ReadAloud, ReadButton


def highlighted(source: str, language: str, attrs: str = "", *, mode: str = "dark") -> str:
    try:
        lexer = get_lexer_by_name(language or "text")
    except ClassNotFound:
        lexer = get_lexer_by_name("text")
    colors = TOKENS[mode]
    style = "friendly" if mode == "light" else "native"
    content = highlight(source, lexer, HtmlFormatter(noclasses=True, style=style, nowrap=True))
    language_label = escape((language.strip() or "Code")[:32])
    # QTextDocument supports table cell padding reliably. Keeping the fence as
    # one complete table also avoids Markdown's nested pre/div wrappers.
    return (
        "<table width='100%' cellspacing='0' cellpadding='12' "
        f"style='background-color:{colors['code']};color:{colors['text']};'><tr><td>"
        f"<span style='font-size:11px;color:{colors['muted']};'>{language_label}</span>"
        "<pre style='margin-top:8px;margin-bottom:0;white-space:pre-wrap;'>"
        f"{content}</pre></td></tr></table>"
    )


MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")


def _render_fence(
    renderer: RendererHTML,
    tokens: Sequence[Token],
    index: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    token = tokens[index]
    info = token.info.strip().split(maxsplit=1)
    return highlighted(token.content, info[0] if info else "", mode=env.get("mode", "dark"))


MARKDOWN.add_render_rule("fence", _render_fence)


class _MessageBrowser(QTextBrowser):
    width_changed = Signal()

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Wheel events sent to QTextBrowser's viewport can otherwise get
        # swallowed by its own (hidden) scroll bars.
        ancestor = self.parentWidget()
        while ancestor is not None:
            if isinstance(ancestor, QScrollArea):
                QApplication.sendEvent(ancestor.verticalScrollBar(), event)
                return
            ancestor = ancestor.parentWidget()
        event.ignore()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.width_changed.emit()


class ChatMessage(QFrame):
    def __init__(
        self, role: str, text: str, parent: QWidget | None = None, *,
        reader: ReadAloud | None = None, plain_history: bool = False
    ) -> None:
        super().__init__(parent)
        self.setObjectName("userMessage" if role == "user" else "assistantMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._mode = self.window().property("themeMode") or "dark"
        self._is_user = role == "user"
        self._plain_history = plain_history
        self._allow_visuals = role == "assistant"
        self._body_signature: tuple = ()
        self.browsers: list[_MessageBrowser] = []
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
        layout.addLayout(self._heading(role, reader))
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8)
        layout.addWidget(self.body)
        self.code_buttons = QWidget()
        self.code_layout = QGridLayout(self.code_buttons)
        self.code_layout.setContentsMargins(0, 0, 0, 0)
        self.code_layout.setSpacing(6)
        self.code_layout.setColumnStretch(3, 1)
        layout.addWidget(self.code_buttons)
        self.code_buttons.hide()
        self.update_text(text)

    def _heading(self, role: str, reader: ReadAloud | None) -> QHBoxLayout:
        top = QHBoxLayout()
        label = QLabel("You" if role == "user" else "naadan.ai" if role == "assistant" else role.title())
        label.setObjectName("messageRole")
        top.addWidget(label)
        top.addStretch()
        self.read = ReadButton(reader, self._spoken_text) if role == "assistant" and reader else None
        if self.read is not None:
            top.addWidget(self.read)
            self.read.hide()
        copy = QPushButton("Copy")
        copy.setObjectName("messageCopy")
        copy.setToolTip("Copy message")
        copy.setAccessibleName("Copy your message" if self._is_user else "Copy response")
        copy.setCursor(Qt.CursorShape.PointingHandCursor)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text))
        top.addWidget(copy)
        return top

    def _spoken_text(self) -> str:
        parts = []
        for index in range(self.body_layout.count()):
            item = self.body_layout.itemAt(index)
            widget = item.widget() if item else None
            if isinstance(widget, QTextBrowser):
                parts.append(widget.toPlainText())
            elif isinstance(widget, LessonVisual):
                parts.append(widget.description)
        return "\n".join(parts).strip()

    def apply_theme(self, mode: str) -> None:
        if self._mode != mode:
            self._mode = mode
            if not self._streaming and ("```" in self.text or "~~~" in self.text):
                self.update_text(self.text)

    def _new_browser(self) -> _MessageBrowser:
        browser = _MessageBrowser()
        browser.width_changed.connect(self._size_browser)
        browser.setObjectName("messageBody")
        browser.setOpenLinks(False)
        browser.setOpenExternalLinks(False)
        browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        browser.setFrameShape(QFrame.Shape.NoFrame)
        browser.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        browser.document().setDocumentMargin(0)
        browser.document().setDefaultStyleSheet(
            "p { margin: 0 0 12px; line-height: 145%; } "
            "h1 { font-size: 23px; margin-top:16px; margin-bottom:10px; } "
            "h2 { font-size: 20px; margin-top:16px; margin-bottom:9px; } "
            "h3 { font-size: 17px; margin-top:12px; margin-bottom:8px; } "
            "pre { white-space: pre-wrap; font-family:'JetBrains Mono',Consolas,monospace; font-size:13px; } "
            "code { font-family:'JetBrains Mono',Consolas,monospace; font-size:13px; } "
            "li { margin-bottom:6px; } table { margin-top:8px; margin-bottom:12px; }"
        )
        return browser

    def _segments(self, text: str) -> list[tuple[str, object]]:
        segments: list[tuple[str, object]] = []
        text_tokens = []
        visuals = 0
        self._code_blocks: list[str] = []
        for token in MARKDOWN.parse(text):
            visual = None
            if (
                self._allow_visuals
                and token.type == "fence"
                and token.info.strip() == "naadan-visual"
                and visuals < 3
            ):
                visual = parse_visual(token.content)
            if visual is None:
                if token.type == "fence":
                    self._code_blocks.append(token.content)
                text_tokens.append(token)
                continue
            segments.append(
                ("text", MARKDOWN.renderer.render(text_tokens, MARKDOWN.options, {"mode": self._mode}))
            )
            segments.append(("visual", visual))
            text_tokens = []
            visuals += 1
        segments.append(
            ("text", MARKDOWN.renderer.render(text_tokens, MARKDOWN.options, {"mode": self._mode}))
        )
        return segments

    def append_stream(self, chunk: str) -> None:
        """Append inert text without reparsing Markdown, highlighting or stealing selection."""
        if not chunk:
            return
        self._streaming = True
        self.text += chunk
        browser = self.browsers[-1]
        browser.show()
        cursor = QTextCursor(browser.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(chunk)
        self._size_browser()

    def update_text(self, text: str) -> None:
        self._streaming = False
        self.text = text
        if self._plain_history:
            self._code_blocks = []
            segments = [("text", escape(text).replace("\n", "<br>"))]
        else:
            segments = self._segments(text)
        signature = tuple(
            (kind, json.dumps(value, sort_keys=True) if kind == "visual" else "") for kind, value in segments
        )
        if signature != self._body_signature:
            self._body_signature = signature
            self.browsers = []
            while self.body_layout.count():
                item = self.body_layout.takeAt(0)
                widget = item.widget() if item else None
                if widget is not None:
                    widget.setParent(None)
                    widget.deleteLater()
            for kind, value in segments:
                if kind == "visual":
                    assert isinstance(value, dict)  # noqa: S101 -- Validated visual/text variant.
                    self.body_layout.addWidget(LessonVisual(value))
                else:
                    browser = self._new_browser()
                    self.browsers.append(browser)
                    self.body_layout.addWidget(browser)
            self.browser = self.browsers[0]
        for browser, (_, rendered) in zip(
            self.browsers, (part for part in segments if part[0] == "text"), strict=False
        ):
            # No JS, raw model HTML or image downloads. Visual labels are native plain text.
            assert isinstance(rendered, str)  # noqa: S101 -- Validated visual/text variant.
            safe_rendered = re.sub(r"<img\b[^>]*>", "[image omitted]", rendered)
            browser.setVisible(bool(safe_rendered.strip()))
            browser.setHtml(safe_rendered)
        self._size_browser()

    def _size_browser(self) -> None:
        # The outer conversation owns scrolling; each document gets its complete height.
        for browser in self.browsers:
            width = max(1, browser.viewport().width())
            if browser.document().textWidth() != width:
                browser.document().setTextWidth(width)
            height = max(24, math.ceil(browser.document().size().height()) + 3)
            if browser.height() != height:
                browser.setFixedHeight(height)

    def finish(self) -> None:
        if self._streaming:
            self.update_text(self.text)
        if self.read is not None:
            self.read.setVisible(bool(self.text.strip()))
        while self.code_layout.count():
            item = self.code_layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
        blocks = self._code_blocks
        self.code_buttons.setVisible(bool(blocks))
        for number, code in enumerate(blocks, 1):
            button = QPushButton(f"Copy code {number}")
            button.setObjectName("messageCopy")
            button.setToolTip(f"Copy code block {number}")
            button.clicked.connect(lambda checked=False, value=code: QApplication.clipboard().setText(value))
            self.code_layout.addWidget(
                button, (number - 1) // 3, (number - 1) % 3, Qt.AlignmentFlag.AlignLeft
            )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._is_user:
            self.surface.setMaximumWidth(max(200, min(680, int(self.width() * 0.82))))
        if event.size().width() != event.oldSize().width():
            self._size_browser()

    def showEvent(self, event: QShowEvent) -> None:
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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_height)
        self.textChanged.connect(self._fit_height)
        self._fit_height()

    def _fit_height(self, *_: QSizeF) -> None:
        lines = 0
        block = self.document().begin()
        while block.isValid() and lines < 12:
            lines += max(1, block.layout().lineCount())
            block = block.next()
        height = lines * self.fontMetrics().lineSpacing() + 2 * self.document().documentMargin() + 6
        self.setFixedHeight(max(38, min(126, math.ceil(height))))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_height()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.submitted.emit()
            return
        super().keyPressEvent(event)
