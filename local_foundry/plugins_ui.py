"""Native, explicit app connections; credentials remain in their approved scope."""

from __future__ import annotations

import json
from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QWidget,
)

from local_foundry.events import State, Task
from local_foundry.plugins import CATALOG, Connection, PluginError, PluginManager, PluginSpec
from local_foundry.ui.plugin_layout import _monogram, build_plugins


class PluginPage(QWidget):
    account: QLabel
    api_key: QLineEdit
    api_key_label: QLabel
    app_category: QLabel
    app_icon: QLabel
    app_name: QLabel
    capabilities: QLabel
    catalog: QListWidget
    connect_button: QPushButton
    connection_label: QLabel
    count: QLabel
    credentials: QWidget
    data_section: QFrame
    description: QLabel
    detail: QFrame
    detail_scroll: QScrollArea
    disconnect_button: QPushButton
    empty_detail: QLabel
    endpoint: QLineEdit
    endpoint_label: QLabel
    help_text: QLabel
    load_button: QPushButton
    no_matches: QLabel
    output: QPlainTextEdit
    reconnect_button: QPushButton
    remember_connection: QCheckBox
    search: QLineEdit
    setup_button: QPushButton
    status: QLabel
    token: QLineEdit
    token_label: QLabel
    use_button: QPushButton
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
        build_plugins(self)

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
                except PluginError:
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
