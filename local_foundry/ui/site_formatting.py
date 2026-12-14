"""Small inert Sites labels and formatting helpers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
)


def _label(text: str, name: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    if name:
        widget.setObjectName(name)
    return widget


def _button(text: str, callback: Callable[[], None], name: str = "secondaryCompact") -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setMinimumHeight(32)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(callback)
    return widget


def _value(value: object, limit: int = 4000) -> str:
    return str(value or "").replace("\x00", "")[:limit]


def _tooltip(value: str) -> str:
    return "<qt>" + escape(value).replace("\n", "<br>") + "</qt>"


def _local_date(value: object) -> str:
    """Saved timestamps are UTC; show a readable date in the laptop's timezone."""
    try:
        date = datetime.fromisoformat(_value(value, 80).replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        date = date.astimezone()
        return f"{date.day} {date:%b %Y} · {date:%I:%M %p}".replace("· 0", "· ")
    except (ValueError, OverflowError, OSError):
        return "Date unavailable" if value else ""
