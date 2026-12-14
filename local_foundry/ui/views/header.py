"""Focused native header widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.views.common import button, label


class HeaderView(QWidget):
    EXPORTED_FIELDS = (
        "connect_phone_button",
        "conversation_title",
        "delete_chat_button",
        "page_title",
        "restart_button",
        "retry_button",
        "stop",
        "task_status",
        "update_banner",
        "update_message",
    )
    delete_requested = Signal()
    stop_requested = Signal()
    retry_requested = Signal()
    phone_requested = Signal()
    unload_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()
    restart_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        header, header_frame, layout, more = self._header_actions()
        self._update_banner(header, header_frame, layout, more)

    def _header_actions(self) -> tuple[QHBoxLayout, QFrame, QVBoxLayout, QPushButton]:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header_frame = QFrame()
        header_frame.setObjectName("appHeader")
        header = QHBoxLayout(header_frame)
        header.setContentsMargins(24, 10, 20, 10)
        header.setSpacing(8)
        self.page_title = label("Chat", "pageTitle")
        header.addWidget(self.page_title)
        self.conversation_title = label("New conversation", "muted")
        self.conversation_title.setMaximumWidth(180)
        self.conversation_title.setWordWrap(False)
        header.addWidget(self.conversation_title)
        self.delete_chat_button = button("Delete chat", self.delete_requested.emit, "ghost")
        self.delete_chat_button.setToolTip("Delete the current conversation and its messages")
        header.addWidget(self.delete_chat_button)
        header.addStretch()
        self.task_status = label("Ready", "taskStatus")
        header.addWidget(self.task_status)
        self.stop = button("Stop", self.stop_requested.emit, "stop")
        self.stop.setEnabled(False)
        self.stop.hide()
        header.addWidget(self.stop)
        self.retry_button = button("Retry", self.retry_requested.emit, "ghost")
        self.retry_button.hide()
        header.addWidget(self.retry_button)
        self.connect_phone_button = button("Connect phone", self.phone_requested.emit, "connectionButton")
        header.addWidget(self.connect_phone_button)
        more = button("···", lambda: None, "ghost")
        return header, header_frame, layout, more

    def _update_banner(
        self, header: QHBoxLayout, header_frame: QFrame, layout: QVBoxLayout, more: QPushButton
    ) -> None:
        more.setAccessibleName("More options")
        more_menu = QMenu(self)
        more_menu.addAction("Free model memory", self.unload_requested.emit)
        more_menu.addAction("Settings", self.settings_requested.emit)
        more_menu.addAction("Quit naadan.ai", self.quit_requested.emit)
        more.setMenu(more_menu)
        header.addWidget(more)
        layout.addWidget(header_frame)
        self.update_banner = QFrame()
        self.update_banner.setObjectName("updateBanner")
        update_row = QHBoxLayout(self.update_banner)
        update_row.setContentsMargins(24, 8, 20, 8)
        self.update_message = label("Update installed — restart to finish", "componentTitle")
        update_row.addWidget(self.update_message, 1)
        self.restart_button = button("Restart now", self.restart_requested.emit, "secondaryCompact")
        update_row.addWidget(self.restart_button)
        self.update_banner.hide()
        layout.addWidget(self.update_banner)
