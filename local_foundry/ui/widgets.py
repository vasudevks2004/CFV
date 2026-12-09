"""Small shared visual primitives."""

from collections.abc import Callable

from PySide6.QtWidgets import QLabel, QPushButton


def label(text: str, style: str = "") -> QLabel:
    widget = QLabel(text)
    if style:
        widget.setObjectName(style)
    widget.setWordWrap(True)
    return widget


def button(text: str, action: Callable, style: str = "") -> QPushButton:
    widget = QPushButton(text)
    widget.clicked.connect(action)
    if style:
        widget.setObjectName(style)
    return widget
