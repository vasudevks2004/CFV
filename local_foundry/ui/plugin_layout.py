"""Native plugin field construction, kept separate from connection operations."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from local_foundry.plugins import PluginSpec

if TYPE_CHECKING:
    from local_foundry.plugins_ui import PluginPage


def _label(text: str, style: str = "muted") -> QLabel:
    result = QLabel(text)
    result.setObjectName(style)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    return result


def _button(text: str, action: Callable, style: str = "") -> QPushButton:
    result = QPushButton(text)
    result.clicked.connect(action)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    if style:
        result.setObjectName(style)
    return result


def _monogram(spec: PluginSpec) -> QIcon:
    """A neutral app initial, rather than a borrowed product logo."""
    pixmap = QPixmap(36, 36)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#545755"))
    painter.drawRoundedRect(0, 0, 36, 36, 9, 9)
    painter.setPen(QColor("#faf9f5"))
    font = painter.font()
    font.setPixelSize(16)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, spec.name[0])
    painter.end()
    return QIcon(pixmap)


def _plugin_heading(self: PluginPage) -> tuple[QHBoxLayout, QVBoxLayout, QWidget, QVBoxLayout]:
    layout = QVBoxLayout(self)
    layout.setSpacing(18)
    title_row = QHBoxLayout()
    title_row.addWidget(_label("Your apps, connected.", "title"))
    title_row.addStretch()
    self.count = _label("0 connected", "badge")
    self.count.setWordWrap(False)
    title_row.addWidget(self.count, alignment=Qt.AlignmentFlag.AlignVCenter)
    layout.addLayout(title_row)
    layout.addWidget(
        _label(
            "Connect an account, choose what to load, and add the useful parts to your chat.",
            "pluginSubtitle",
        )
    )
    body = QHBoxLayout()
    body.setSpacing(22)
    catalog_panel = QWidget()
    catalog_panel.setFixedWidth(210)
    catalog_layout = QVBoxLayout(catalog_panel)
    catalog_layout.setContentsMargins(0, 0, 0, 0)
    catalog_layout.setSpacing(10)
    self.search = QLineEdit()
    self.search.setPlaceholderText("Find an app…")
    self.search.setAccessibleName("Search plugins")
    self.search.setClearButtonEnabled(True)
    self.search.textChanged.connect(self.refresh_connections)
    return body, catalog_layout, catalog_panel, layout


def _plugin_catalog(
    self: PluginPage, body: QHBoxLayout, catalog_layout: QVBoxLayout, catalog_panel: QWidget
) -> tuple[QVBoxLayout, QVBoxLayout, QWidget, QHBoxLayout]:
    catalog_layout.addWidget(self.search)
    self.catalog = QListWidget()
    self.catalog.setObjectName("pluginCatalog")
    self.catalog.setAccessibleName("Available app plugins")
    self.catalog.setIconSize(QSize(36, 36))
    self.catalog.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    self.catalog.currentItemChanged.connect(self._selection_changed)
    catalog_layout.addWidget(self.catalog, 1)
    self.no_matches = _label("No apps match your search.")
    catalog_layout.addWidget(self.no_matches)
    body.addWidget(catalog_panel)
    self.detail_scroll = QScrollArea()
    self.detail_scroll.setWidgetResizable(True)
    self.detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    detail_shell = QWidget()
    detail_layout = QVBoxLayout(detail_shell)
    detail_layout.setContentsMargins(0, 0, 8, 0)
    detail_layout.setSpacing(14)
    self.detail = QFrame()
    self.detail.setObjectName("pluginCard")
    card = QVBoxLayout(self.detail)
    card.setContentsMargins(22, 22, 22, 22)
    card.setSpacing(14)
    heading = QHBoxLayout()
    self.app_icon = QLabel()
    self.app_icon.setFixedSize(42, 42)
    heading.addWidget(self.app_icon)
    return card, detail_layout, detail_shell, heading


def _plugin_description(self: PluginPage, card: QVBoxLayout, heading: QHBoxLayout) -> QVBoxLayout:
    titles = QVBoxLayout()
    titles.setSpacing(4)
    self.app_name = _label("", "pluginName")
    self.app_category = _label("", "pluginSubtitle")
    titles.addWidget(self.app_name)
    titles.addWidget(self.app_category)
    heading.addLayout(titles, 1)
    self.connection_label = _label("Not connected", "pluginState")
    self.connection_label.setWordWrap(False)
    heading.addWidget(self.connection_label, alignment=Qt.AlignmentFlag.AlignVCenter)
    card.addLayout(heading)
    self.description = _label("", "pluginSubtitle")
    card.addWidget(self.description)
    self.capabilities = _label("", "muted")
    card.addWidget(self.capabilities)
    self.setup_button = _button("Connection instructions ↗", self.open_setup, "ghost")
    self.setup_button.setAccessibleName("Open official connection instructions")
    card.addWidget(self.setup_button, alignment=Qt.AlignmentFlag.AlignLeft)
    self.credentials = QWidget()
    credentials_layout = QVBoxLayout(self.credentials)
    credentials_layout.setContentsMargins(0, 0, 0, 0)
    credentials_layout.setSpacing(8)
    self.help_text = _label("", "muted")
    credentials_layout.addWidget(self.help_text)
    self.endpoint_label = _label("Table endpoint", "pluginField")
    credentials_layout.addWidget(self.endpoint_label)
    self.endpoint = QLineEdit()
    return credentials_layout


def _plugin_credentials(self: PluginPage, card: QVBoxLayout, credentials_layout: QVBoxLayout) -> QHBoxLayout:
    self.endpoint.setPlaceholderText("https://your-project.supabase.co/rest/v1/your_table")
    self.endpoint.setAccessibleName("Supabase table endpoint")
    credentials_layout.addWidget(self.endpoint)
    self.api_key_label = _label("Publishable key", "pluginField")
    credentials_layout.addWidget(self.api_key_label)
    self.api_key = QLineEdit()
    self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
    self.api_key.setPlaceholderText("sb_publishable_…")
    self.api_key.setAccessibleName("Supabase publishable key")
    credentials_layout.addWidget(self.api_key)
    self.token_label = _label("Access token", "pluginField")
    credentials_layout.addWidget(self.token_label)
    self.token = QLineEdit()
    self.token.setEchoMode(QLineEdit.EchoMode.Password)
    self.token.setAccessibleName("Plugin access token")
    self.token.returnPressed.connect(self.connect_selected)
    credentials_layout.addWidget(self.token)
    self.remember_connection = QCheckBox("Remember this connection securely on this Windows account")
    self.remember_connection.setEnabled(self.manager.vault is not None)
    credentials_layout.addWidget(self.remember_connection)
    card.addWidget(self.credentials)
    self.account = _label("", "pluginSubtitle")
    card.addWidget(self.account)
    controls = QHBoxLayout()
    controls.setSpacing(10)
    self.connect_button = _button("Connect && verify", self.connect_selected, "primary")
    self.disconnect_button = _button("Disconnect", self.disconnect_selected, "ghost")
    return controls


def _plugin_operations(
    self: PluginPage, card: QVBoxLayout, controls: QHBoxLayout, detail_layout: QVBoxLayout
) -> QVBoxLayout:
    controls.addWidget(self.connect_button)
    self.reconnect_button = _button("Reconnect saved account", self.reconnect_selected)
    controls.addWidget(self.reconnect_button)
    controls.addWidget(self.disconnect_button)
    controls.addStretch()
    card.addLayout(controls)
    self.status = _label("", "pluginSubtitle")
    self.status.setAccessibleName("Plugin operation status")
    self.status.setTextFormat(Qt.TextFormat.PlainText)
    card.addWidget(self.status)
    self.load_button = _button("Load data", self.load_selected)
    card.addWidget(self.load_button, alignment=Qt.AlignmentFlag.AlignLeft)
    detail_layout.addWidget(self.detail)
    self.data_section = QFrame()
    self.data_section.setObjectName("pluginCard")
    data_layout = QVBoxLayout(self.data_section)
    data_layout.setContentsMargins(18, 16, 18, 16)
    data_layout.setSpacing(10)
    data_layout.addWidget(_label("Loaded from this app", "pluginField"))
    self.output = QPlainTextEdit()
    self.output.setReadOnly(True)
    self.output.setAccessibleName("Loaded plugin data")
    self.output.setMinimumHeight(160)
    self.output.setMaximumHeight(260)
    data_layout.addWidget(self.output)
    self.use_button = _button("Add to chat", self.use_in_chat, "primary")
    self.use_button.setToolTip("Append this data to your draft. You decide when to send it.")
    return data_layout


def _plugin_data_footer(
    self: PluginPage,
    body: QHBoxLayout,
    data_layout: QVBoxLayout,
    detail_layout: QVBoxLayout,
    detail_shell: QWidget,
    layout: QVBoxLayout,
) -> None:
    data_layout.addWidget(self.use_button, alignment=Qt.AlignmentFlag.AlignLeft)
    detail_layout.addWidget(self.data_section)
    self.empty_detail = _label("Choose an app from the list.", "pluginSubtitle")
    detail_layout.addWidget(self.empty_detail)
    detail_layout.addStretch()
    self.detail_scroll.setWidget(detail_shell)
    body.addWidget(self.detail_scroll, 1)
    layout.addLayout(body, 1)
    layout.addWidget(
        _label(
            (
                "Saving a connection is optional and protected by your Windows "
                "account. Nothing is fetched until you connect or load data."
            ),
            "composerHint",
        )
    )


def build_plugins(page: PluginPage) -> None:
    body, catalog_layout, catalog_panel, layout = _plugin_heading(page)
    card, detail_layout, detail_shell, heading = _plugin_catalog(page, body, catalog_layout, catalog_panel)
    credentials_layout = _plugin_description(page, card, heading)
    controls = _plugin_credentials(page, card, credentials_layout)
    data_layout = _plugin_operations(page, card, controls, detail_layout)
    _plugin_data_footer(page, body, data_layout, detail_layout, detail_shell, layout)
