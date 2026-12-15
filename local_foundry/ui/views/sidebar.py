"""Focused native sidebar widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from local_foundry.assistant_name import DEFAULT_NAME
from local_foundry.branding import APP_NAME
from local_foundry.theme import ASSETS
from local_foundry.ui.views.common import button, label


class SidebarView(QFrame):
    EXPORTED_FIELDS = (
        "brand_logo",
        "brand_wordmark",
        "chat_sidebar",
        "history",
        "history_empty",
        "nav",
        "network",
        "new_chat_button",
        "resources",
        "search",
        "sidebar_stack",
        "tools_button",
    )
    new_chat_requested = Signal()
    navigate_requested = Signal(int)
    workspace_requested = Signal()
    search_changed = Signal(str)
    conversation_requested = Signal(QListWidgetItem)
    history_menu_requested = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        side = self._brand_and_navigation()
        self._navigation_actions(side)
        self._conversation_sidebar(side)
        self._history_and_status(side)

    def _brand_and_navigation(self) -> QVBoxLayout:
        sidebar = self
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(232)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 14, 16)
        side.setSpacing(8)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 10)
        brand.setSpacing(10)
        self.brand_logo = QLabel()
        self.brand_logo.setPixmap(
            QPixmap(str(ASSETS / "brand/icon-512.png")).scaled(
                30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        )
        self.brand_logo.setFixedSize(30, 30)
        brand.addWidget(self.brand_logo)
        self.brand_wordmark = label(APP_NAME, "brandWordmark")
        brand.addWidget(self.brand_wordmark)
        brand.addStretch()
        side.addLayout(brand)
        self.new_chat_button = button("New chat", self.new_chat_requested.emit, "sidebarButton")
        self.new_chat_button.setToolTip("Start a new conversation · Ctrl+N")
        self.new_chat_button.setAccessibleName("New chat")
        side.addWidget(self.new_chat_button)
        side.addSpacing(12)
        self.nav = QListWidget()
        self.nav.setObjectName("navigation")
        self.nav.setAccessibleName("Workspace navigation")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return side

    def _navigation_actions(self, side: QVBoxLayout) -> None:
        self.nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        names = [
            ("Chat", "message-square"),
            ("Work", "folder-code"),
            ("Images", "image"),
            ("Memory", "brain"),
            ("Recipes", "sparkles"),
            ("Plugins", "plug"),
            ("Settings", "settings"),
            ("Sites", "folder-code"),
            (DEFAULT_NAME, "sparkles"),
        ]
        for name, _ in names:
            item = QListWidgetItem(name)
            item.setSizeHint(QSize(180, 36))
            self.nav.addItem(item)
        self.nav.currentRowChanged.connect(self.navigate_requested.emit)
        self.nav.itemClicked.connect(lambda item: self.navigate_requested.emit(self.nav.row(item)))
        for index in range(2, 7):
            self.nav.item(index).setHidden(True)
        self.nav.setFixedHeight(152)
        side.addWidget(self.nav)
        tools_menu = QMenu(self)
        for index in range(2, 6):
            action = tools_menu.addAction(self.nav.item(index).text())
            action.triggered.connect(lambda checked=False, value=index: self.navigate_requested.emit(value))
        self.tools_button = button("More tools", lambda: None, "ghost")
        self.tools_button.setMenu(tools_menu)
        tools_menu.addAction("Project workspace", self.workspace_requested.emit)
        side.addWidget(self.tools_button)
        side.addSpacing(14)

    def _conversation_sidebar(self, side: QVBoxLayout) -> None:
        self.sidebar_stack = QStackedWidget()
        self.chat_sidebar = QWidget()
        chat_side = QVBoxLayout(self.chat_sidebar)
        chat_side.setContentsMargins(0, 0, 0, 0)
        chat_side.setSpacing(8)
        chat_side.addWidget(label("Conversations", "sidebarSection"))
        self.search = QLineEdit()
        self.search.setObjectName("sidebarSearch")
        self.search.setPlaceholderText("Search chats…")
        self.search.setAccessibleName("Search conversations")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.search_changed.emit)
        chat_side.addWidget(self.search)
        self.history_empty = label("Your chats will appear here.", "muted")
        self.history_empty.setContentsMargins(10, 8, 4, 0)
        chat_side.addWidget(self.history_empty)
        self.history = QListWidget()
        self.history.setObjectName("conversationHistory")
        self.history.setAccessibleName("Conversation history")
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.history.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.history.itemClicked.connect(self.conversation_requested.emit)
        self.history.itemActivated.connect(self.conversation_requested.emit)
        self.history.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.history.customContextMenuRequested.connect(self.history_menu_requested.emit)
        chat_side.addWidget(self.history, 1)
        self.sidebar_stack.addWidget(self.chat_sidebar)
        side.addWidget(self.sidebar_stack, 1)
        side.addSpacing(12)
        side.addWidget(button("Settings", lambda: self.navigate_requested.emit(6), "sidebarButton"))

    def _history_and_status(self, side: QVBoxLayout) -> None:
        self.network = label("●  Local processing · offline", "status")
        side.addWidget(self.network)
        self.resources = label("AI runs on your laptop", "muted")
        side.addWidget(self.resources)
