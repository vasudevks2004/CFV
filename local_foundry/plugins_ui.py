"""Native, explicit app connections. Credentials and loaded data stay in this session."""

import json
from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from local_foundry.events import State, Task
from local_foundry.plugins import CATALOG, Connection, PluginManager, PluginSpec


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


class PluginPage(QWidget):
    context_ready = Signal(str, str, str)

    def __init__(self, manager: PluginManager, run_job: Callable, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.run_job = run_job
        self._busy = False
        self._pending_action: tuple[str, str] | None = None
        self._loaded: dict[str, str] = {}
        self._selected = ""
        self._building_catalog = False
        self._build()
        self.refresh_connections()

    @property
    def selected_provider(self) -> str:
        return self._selected

    def _build(self) -> None:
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

    def refresh_connections(self, *args: object) -> None:
        previous = self._selected
        query = self.search.text().casefold().strip()
        self._building_catalog = True
        self.catalog.clear()
        selected_item = None
        connections = self.manager.snapshot()
        self.count.setText(f"{len(connections)} connected")
        for spec in CATALOG:
            if query and query not in f"{spec.name} {spec.description} {spec.category}".casefold():
                continue
            state = "Connected" if spec.id in connections else spec.category
            item = QListWidgetItem(_monogram(spec), f"{spec.name}\n{state}")
            item.setSizeHint(QSize(190, 70))
            item.setData(Qt.ItemDataRole.UserRole, spec.id)
            item.setToolTip(spec.description)
            self.catalog.addItem(item)
            if spec.id == previous:
                selected_item = item
        self._building_catalog = False
        self.no_matches.setVisible(self.catalog.count() == 0)
        if selected_item is not None:
            self.catalog.setCurrentItem(selected_item)
        elif self.catalog.count():
            self.catalog.setCurrentRow(0)
        else:
            self._selected = ""
            self._render()

    def _selection_changed(self, item: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if self._building_catalog:
            return
        provider = str(item.data(Qt.ItemDataRole.UserRole)) if item else ""
        if provider != self._selected:
            self.token.clear()
            self.api_key.clear()
            self.endpoint.clear()
            self.status.clear()
        self._selected = provider
        self._render()

    def _spec(self) -> PluginSpec | None:
        return next((spec for spec in CATALOG if spec.id == self._selected), None)

    def _render(self) -> None:
        spec = self._spec()
        self.detail.setVisible(spec is not None)
        self.empty_detail.setVisible(spec is None)
        if spec is None:
            self.data_section.hide()
            return
        connection = self.manager.connection(spec.id)
        connected = connection is not None
        self.app_name.setText(spec.name)
        self.app_category.setText(spec.category)
        self.app_icon.setPixmap(_monogram(spec).pixmap(36, 36))
        self.description.setText(spec.description)
        self.capabilities.setText("Available here: " + " · ".join(spec.capabilities))
        self.help_text.setText(spec.help_text)
        self.connection_label.setText("●  Connected" if connected else "Not connected")
        self.connection_label.setProperty("connected", connected)
        self.token.setPlaceholderText(spec.token_placeholder)
        self.token_label.setText("User access token (optional)" if spec.requires_endpoint else "Access token")
        for widget in (self.endpoint_label, self.endpoint, self.api_key_label, self.api_key):
            widget.setVisible(spec.requires_endpoint)
        self.credentials.setVisible(not connected)
        self.account.setVisible(connected)
        self.account.setText(f"Connected as {connection.account}" if connection else "")
        self.connect_button.setVisible(not connected)
        self.reconnect_button.setVisible(not connected and self.manager.saved(spec.id))
        self.disconnect_button.setVisible(connected)
        self.load_button.setVisible(connected)
        self.load_button.setText(spec.read_label)
        loaded = self._loaded.get(spec.id, "")
        self.output.setPlainText(loaded)
        self.data_section.setVisible(bool(loaded))
        self._update_enabled()

    def _update_enabled(self) -> None:
        available = not self._busy and bool(self._selected)
        connected = bool(self._selected) and self.manager.connection(self._selected) is not None
        self.catalog.setEnabled(not self._busy)
        self.search.setEnabled(not self._busy)
        self.credentials.setEnabled(available)
        for widget in (
            self.connect_button,
            self.reconnect_button,
            self.disconnect_button,
            self.load_button,
            self.use_button,
        ):
            widget.setEnabled(available)
        self.disconnect_button.setEnabled(available and connected)
        self.load_button.setEnabled(available and connected)
        self.use_button.setEnabled(available and bool(self._loaded.get(self._selected)))

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        if not busy:
            self._pending_action = None
            self.refresh_connections()
        self._update_enabled()

    def show_error(self, error: str) -> None:
        if self._pending_action is not None:
            provider, action = self._pending_action
            if action == "connect":
                self.manager.disconnect(provider, forget=False)
            self.status.setText(error)
            self.status.setProperty("error", True)
            self._loaded.pop(self._selected, None)
            self.data_section.hide()

    def open_setup(self) -> None:
        spec = self._spec()
        if spec:
            QDesktopServices.openUrl(QUrl(spec.setup_url))

    def connect_selected(self) -> None:
        spec = self._spec()
        if spec is None or self._busy:
            return
        token, endpoint, api_key = (
            self.token.text().strip(),
            self.endpoint.text().strip(),
            self.api_key.text().strip(),
        )
        self.status.setText(f"Verifying your {spec.name} connection…")
        self.status.setProperty("error", False)
        self._pending_action = (spec.id, "connect")

        def operation(task: Task) -> Connection:
            task.transition(State.WORKING, f"Connecting to {spec.name}")
            return self.manager.connect(
                spec.id, token, endpoint=endpoint, api_key=api_key, cancel=task.cancel
            )

        def connected(connection: Connection) -> None:
            if self.remember_connection.isChecked():
                try:
                    self.manager.remember(spec.id)
                except Exception:
                    self.status.setText("Connected for this session. Windows could not save it securely.")
                    self.refresh_connections()
                    return
            self.token.clear()
            self.api_key.clear()
            self.endpoint.clear()
            self.status.setText(f"Connection verified for {connection.account}. Choose what to load below.")
            self.refresh_connections()

        if not self.run_job(operation, connected):
            self._pending_action = None
            self.status.setText("Finish the current task before connecting an app.")

    def reconnect_selected(self) -> None:
        spec = self._spec()
        if spec is None or self._busy:
            return
        self._pending_action = (spec.id, "connect")
        self.status.setText("Verifying the saved connection…")

        def operation(task: Task) -> Connection:
            task.transition(State.WORKING, "Verifying saved app connection")
            return self.manager.reconnect(spec.id, task.cancel)

        def connected(connection: Connection) -> None:
            self.status.setText("Saved connection verified. Choose what to load.")
            self.refresh_connections()

        self.run_job(operation, connected)

    def disconnect_selected(self) -> None:
        if not self._selected or self._busy:
            return
        self.manager.disconnect(self._selected)
        self._loaded.pop(self._selected, None)
        self.token.clear()
        self.api_key.clear()
        self.endpoint.clear()
        self.status.setText("Disconnected. This app's session credentials have been cleared.")
        self.refresh_connections()

    def load_selected(self) -> None:
        spec = self._spec()
        if spec is None or self._busy or self.manager.connection(spec.id) is None:
            return
        self.status.setText(f"Loading from {spec.name}…")
        self.status.setProperty("error", False)
        self._pending_action = (spec.id, "read")

        def operation(task: Task) -> dict | list:
            task.transition(State.WORKING, f"Loading from {spec.name}")
            return self.manager.read(spec.id, cancel=task.cancel)

        def loaded(result: dict | list) -> None:
            self._loaded[spec.id] = json.dumps(result, indent=2, ensure_ascii=False)
            self.status.setText("Data loaded. Review it below, then add it to your chat if useful.")
            self._render()
            self.detail_scroll.ensureWidgetVisible(self.data_section)

        if not self.run_job(operation, loaded):
            self._pending_action = None
            self.status.setText("Finish the current task before loading app data.")

    def use_in_chat(self) -> None:
        spec = self._spec()
        if spec is None or self._busy:
            return
        loaded = self._loaded.get(spec.id)
        connection = self.manager.connection(spec.id)
        if loaded and connection:
            self.context_ready.emit(spec.id, connection.account, loaded)
