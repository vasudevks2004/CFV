"""Keep an explicit reading position as a transcript grows or reflows."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QResizeEvent, QShortcut
from PySide6.QtWidgets import QScrollArea, QToolButton

NEAR_END = 24


class TranscriptScroll(QScrollArea):
    """One scroll owner for the entire reply, including late document resizes."""

    def __init__(self, *, follow: bool = True) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.following = follow
        self._anchor = 0
        self._adjusting = False
        self._restore = QTimer(self)
        self._restore.setSingleShot(True)
        self._restore.timeout.connect(self._settle)
        self.jump = QToolButton(self.viewport())
        self.jump.hide()
        if not follow:
            return
        self.jump.setText("↓  Latest")
        self.jump.setObjectName("jumpLatest")
        self.jump.setAccessibleName("Jump to latest message")
        self.jump.setToolTip("Jump to latest message (Ctrl+End)")
        self.jump.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.jump.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jump.clicked.connect(self.to_end)
        shortcut = QShortcut("Ctrl+End", self)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.to_end)
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self._moved)
        bar.rangeChanged.connect(self._resized)
        bar.sliderReleased.connect(self._released)

    def _moved(self, value: int) -> None:
        bar = self.verticalScrollBar()
        if self._adjusting and value == bar.maximum() and value < self._anchor:
            return
        self._anchor = value
        self.following = bar.maximum() - value <= NEAR_END
        self._show_jump()

    def _released(self) -> None:
        self._moved(self.verticalScrollBar().value())
        if self.following:
            self._restore.start(0)

    def _resized(self, minimum: int, maximum: int) -> None:
        # rangeChanged precedes Qt's value clamp. Do not treat a temporary
        # clamp during a widget replacement as a decision to follow the end.
        if not self._adjusting:
            self._adjusting = True
            self._restore.start(0)

    def _settle(self) -> None:
        self._adjusting = False
        bar = self.verticalScrollBar()
        if bar.isSliderDown():
            self._moved(bar.value())
            return
        target = bar.maximum() if self.following else min(self._anchor, bar.maximum())
        bar.setValue(target)
        self._anchor = target
        self._show_jump()

    def to_end(self) -> None:
        self.following = True
        self._settle()

    def _show_jump(self) -> None:
        bar = self.verticalScrollBar()
        show = not self.following and bar.maximum() - bar.value() > NEAR_END
        self.jump.setVisible(show)
        if show:
            self.jump.raise_()
            self._position()

    def _position(self) -> None:
        self.jump.adjustSize()
        view = self.viewport()
        y = max(0, view.height() - self.jump.height() - 10)
        self.jump.move((view.width() - self.jump.width()) // 2, y)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "jump") and self.jump.isVisible():
            self._position()
