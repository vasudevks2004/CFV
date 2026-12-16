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
from local_foundry.theme import ASSETS, icon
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
    settings_toggled = Signal()
    search_changed = Signal(str)
    conversation_requested = Signal(QListWidgetItem)
    history_menu_requested = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None, *, main_home: bool = False) -> None:
        super().__init__(parent)
        self._main_home = main_home
        side = self._brand_and_navigation()
        self._navigation_actions(side)
        self._conversation_sidebar(side)
        self._history_and_status(side)
        if main_home:
            controls = QVBoxLayout(self)
            controls.setContentsMargins(0, 0, 0, 0)
            controls.addWidget(self._full_sidebar, 1)
            self._rail = QWidget()
            rail = QVBoxLayout(self._rail)
            rail.setContentsMargins(0, 12, 0, 0)
            self._expand = button("", self.expand_sidebar, "homeRailIcon")
            self._expand.setFixedSize(25, 25)
            self._expand.setAccessibleName("Expand sidebar")
            self._expand.setToolTip("Expand sidebar")
            rail.addWidget(self._expand, alignment=Qt.AlignmentFlag.AlignHCenter)
            rail.addStretch()
            controls.addWidget(self._rail)
            self._rail.hide()

    def _brand_and_navigation(self) -> QVBoxLayout:
        sidebar = self
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(264 if self._main_home else 232)
        self._full_sidebar = QWidget(self) if self._main_home else sidebar
        side = QVBoxLayout(self._full_sidebar)
        side.setContentsMargins(*(12, 12, 12, 12) if self._main_home else (14, 18, 14, 16))
        side.setSpacing(5 if self._main_home else 8)
        brand = QHBoxLayout()
        brand.setContentsMargins(0 if self._main_home else 8, 0, 0 if self._main_home else 10, 0)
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
        if self._main_home:
            self._collapse = button("", self.collapse_sidebar, "homeRailIcon")
            self._collapse.setFixedSize(24, 24)
            self._collapse.setAccessibleName("Collapse sidebar")
            self._collapse.setToolTip("Collapse sidebar")
            brand.addWidget(self._collapse)
        side.addLayout(brand)
        self.new_chat_button = button("New chat", self.new_chat_requested.emit, "sidebarButton")
        self.new_chat_button.setToolTip("Start a new conversation · Ctrl+N")
        self.new_chat_button.setAccessibleName("New chat")
        if self._main_home:
            self.new_chat_button.setObjectName("homeNewChat")
            self.new_chat_button.setFixedHeight(40)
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
            item.setSizeHint(QSize(180, 31 if self._main_home else 36))
            self.nav.addItem(item)
        self.nav.currentRowChanged.connect(self.navigate_requested.emit)
        self.nav.itemClicked.connect(lambda item: self.navigate_requested.emit(self.nav.row(item)))
        for index in ([0, 2, 3, 4, 5, 6] if self._main_home else range(2, 7)):
            self.nav.item(index).setHidden(True)
        self.nav.setFixedHeight(99 if self._main_home else 152)
        if self._main_home:
            self._dot_badge = QLabel(self.nav.viewport())
            self._dot_badge.setText("assistant")
            self._dot_badge.setObjectName("homeAssistantBadge")
            self._dot_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._dot_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._dot_badge.setGeometry(170, 69, 60, 18)
        side.addWidget(self.nav)
        tools_menu = QMenu(self)
        for index in range(2, 6):
            action = tools_menu.addAction(self.nav.item(index).text())
            action.triggered.connect(lambda checked=False, value=index: self.navigate_requested.emit(value))
        self.tools_button = button("More tools", lambda: None, "ghost")
        self.tools_button.setMenu(tools_menu)
        tools_menu.addAction("Project workspace", self.workspace_requested.emit)
        if self._main_home:
            self.tools_button.hide()
            self._home_tools_menu = tools_menu
        else:
            side.addWidget(self.tools_button)
            side.addSpacing(14)

    def _conversation_sidebar(self, side: QVBoxLayout) -> None:
        self.sidebar_stack = QStackedWidget()
        self.chat_sidebar = QWidget()
        chat_side = QVBoxLayout(self.chat_sidebar)
        chat_side.setContentsMargins(0, 0, 0, 0)
        chat_side.setSpacing(8)
        if not self._main_home:
            chat_side.addWidget(label("Conversations", "sidebarSection"))
        self.search = QLineEdit()
        self.search.setObjectName("sidebarSearch")
        self.search.setPlaceholderText("Search chats…")
        self.search.setAccessibleName("Search conversations")
        if self._main_home:
            self.search.setPlaceholderText("Search chats   Ctrl+K")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.search_changed.emit)
        chat_side.addWidget(self.search)
        if self._main_home:
            chat_side.addWidget(label("Recent chats", "homeSection"))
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
        if not self._main_home:
            side.addWidget(button("Settings", lambda: self.navigate_requested.emit(6), "sidebarButton"))
            return
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(7)
        avatar = button("V", lambda: None, "homeAvatar")
        avatar.setFixedSize(25, 25)
        avatar.setAccessibleName("Vasudev, more tools")
        avatar.setMenu(self._home_tools_menu)
        footer.addWidget(avatar)
        footer.addWidget(label("Vasudev", "homeProfileName"))
        footer.addStretch()
        self._settings = button("", self.settings_toggled.emit, "homeRailIcon")
        self._settings.setFixedSize(24, 24)
        self._settings.setToolTip("Settings")
        self._settings.setAccessibleName("Settings")
        footer.addWidget(self._settings)
        side.addLayout(footer)

    def apply_home_brand(self, mode: str) -> None:
        if not self._main_home:
            return
        dark = mode == "dark"
        ink, accent = ("#F1F4EC", "#A3D63F") if dark else ("#121512", "#386400")
        subtle = "#2C312A" if dark else "#DDE2D8"
        self.brand_logo.setPixmap(
            QPixmap(str(ASSETS / f"brand/home-mark-{mode}.svg")).scaled(
                30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        )
        self.brand_wordmark.setText(
            f'<span style="color:{ink}">naadan<span style="color:{accent}">.</span>ai</span>'
        )
        self.brand_wordmark.setTextFormat(Qt.TextFormat.RichText)
        self.brand_wordmark.setStyleSheet("font-weight:700; font-size:18px; letter-spacing:-0.5px;")
        self._collapse.setIcon(icon("panel-left", ink))
        self._expand.setIcon(icon("panel-left", ink))
        self._expand.setIconSize(QSize(15, 15))
        self._settings.setIcon(icon("settings", ink))
        self._collapse.setIconSize(QSize(15, 15))
        self._settings.setIconSize(QSize(15, 15))
        self.new_chat_button.setIcon(icon("plus", "#121512"))
        self._dot_badge.setStyleSheet(
            f"background:{subtle}; color:{ink}; font-size:10px; border-radius:7px;"
        )

    def collapse_sidebar(self) -> None:
        self._full_sidebar.hide()
        self._rail.show()
        self.setFixedWidth(44)
        self._expand.setFocus()

    def expand_sidebar(self) -> None:
        if self._main_home:
            self._rail.hide()
            self._full_sidebar.show()
            self.setFixedWidth(264)
            self._collapse.setFocus()

    def _history_and_status(self, side: QVBoxLayout) -> None:
        self.network = label("●  Local processing · offline", "status")
        side.addWidget(self.network)
        self.resources = label("AI runs on your laptop", "muted")
        side.addWidget(self.resources)
        if self._main_home:
            self.network.hide()
            self.resources.hide()
