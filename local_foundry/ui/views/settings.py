"""Focused native settings widgets; actions are explicit intents."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from local_foundry import preview
from local_foundry.config import CANDIDATES, Config
from local_foundry.teaching import STYLE_LABELS, normalize_style
from local_foundry.ui.views.common import button, label


class SettingsPage(QScrollArea):
    EXPORTED_FIELDS = (
        "advanced_settings",
        "advanced_settings_toggle",
        "background_toggle",
        "coder",
        "context",
        "enable_network",
        "endpoint",
        "explanation_style",
        "installed_version",
        "login_toggle",
        "network_bearer",
        "network_key",
        "network_output",
        "network_url",
        "provider",
        "readiness_diagnostics",
        "recovery_quit_button",
        "running_version",
        "theme_select",
    )
    theme_changed = Signal(str)
    accent_requested = Signal()
    preferences_requested = Signal()
    phone_requested = Signal()
    apps_requested = Signal()
    backup_requested = Signal()
    restore_requested = Signal()
    export_requested = Signal()
    background_changed = Signal(bool)
    login_changed = Signal(bool)
    health_requested = Signal()
    readiness_requested = Signal()
    quit_requested = Signal()
    recovery_quit_requested = Signal()
    save_requested = Signal()
    runtime_requested = Signal()
    install_requested = Signal()
    rollback_requested = Signal()
    network_requested = Signal()
    settings_requested = Signal()

    def __init__(
        self, config: Config, settings: Mapping[str, Any], login_enabled: bool, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._settings = settings
        self._login_enabled = login_enabled
        appearance, body, layout = self._appearance_layout()
        self._data_and_connection_controls(appearance, layout)
        self._lifecycle_controls(layout)
        advanced_layout = self._runtime_settings(body)
        api_layout, api_options, controls = self._diagnostics_and_api(advanced_layout)
        self._api_credentials(advanced_layout, api_layout, api_options, controls, layout)

    def _appearance_layout(self) -> tuple[QFormLayout, QWidget, QVBoxLayout]:
        page = self
        page.setWidgetResizable(True)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        shell = QWidget()
        page.setWidget(shell)
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        body.setMaximumWidth(720)
        shell_layout.addWidget(body, 1)
        shell_layout.addStretch()
        layout = QVBoxLayout(body)
        layout.setSpacing(12)
        layout.addWidget(label("Settings", "title"))
        layout.addWidget(label("Choose how naadan.ai looks and answers.", "muted"))
        self.running_version = label("Running version: checking…", "muted")
        self.running_version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.running_version)
        self.installed_version = label("", "muted")
        layout.addWidget(self.installed_version)
        layout.addSpacing(8)
        layout.addWidget(label("Appearance and answers", "pageTitle"))
        appearance = QFormLayout()
        appearance.setHorizontalSpacing(24)
        appearance.setVerticalSpacing(10)
        appearance.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.theme_select = QComboBox()
        self.theme_select.addItems(["dark", "light"])
        self.theme_select.setCurrentText(self._settings.get("theme", "dark"))
        self.theme_select.currentTextChanged.connect(self.theme_changed.emit)
        return appearance, body, layout

    def _data_and_connection_controls(self, appearance: QFormLayout, layout: QVBoxLayout) -> None:
        self.theme_select.setMinimumWidth(180)
        appearance.addRow("Theme", self.theme_select)
        appearance.addRow("Accent", button("Choose color", self.accent_requested.emit, "secondaryCompact"))
        appearance.addRow(
            "Answer style", button("Change preferences…", self.preferences_requested.emit, "secondaryCompact")
        )
        layout.addLayout(appearance)
        layout.addSpacing(12)
        layout.addWidget(label("Connections", "pageTitle"))
        connections = QHBoxLayout()
        connections.addWidget(button("Connect phone", self.phone_requested.emit, "secondaryCompact"))
        connections.addWidget(button("Connected apps", self.apps_requested.emit, "secondaryCompact"))
        connections.addStretch()
        layout.addLayout(connections)
        layout.addSpacing(12)
        layout.addWidget(label("Chats and backups", "pageTitle"))
        data_row = QHBoxLayout()
        for title, action in [
            ("Back up now", self.backup_requested.emit),
            ("Restore…", self.restore_requested.emit),
            ("Export…", self.export_requested.emit),
        ]:
            data_row.addWidget(button(title, action, "secondaryCompact"))
        data_row.addStretch()
        layout.addLayout(data_row)
        layout.addSpacing(12)
        layout.addWidget(label("When the app closes", "pageTitle"))
        self.background_toggle = QCheckBox("Keep phone access available when I close the window")
        self.background_toggle.setChecked(self._settings.get("background_enabled", True))

    def _lifecycle_controls(self, layout: QVBoxLayout) -> None:
        self.background_toggle.toggled.connect(self.background_changed.emit)
        layout.addWidget(self.background_toggle)
        layout.addWidget(
            label("Closing the window keeps the app in the tray. Use Quit naadan.ai to stop it.", "muted")
        )
        self.login_toggle = QCheckBox("Open naadan.ai when I sign in to Windows")
        self.login_toggle.setChecked(self._login_enabled)
        if not preview.active():
            self.login_toggle.toggled.connect(self.login_changed.emit)
            layout.addWidget(self.login_toggle)
        else:
            self.login_toggle.setParent(self)
            self.login_toggle.hide()
        service = QHBoxLayout()
        service.addWidget(button("Check local AI", self.health_requested.emit, "secondaryCompact"))
        service.addWidget(button("Check website tools", self.readiness_requested.emit, "secondaryCompact"))
        service.addStretch()
        service.addWidget(button("Quit naadan.ai", self.quit_requested.emit, "ghost"))
        layout.addLayout(service)
        self.recovery_quit_button = button("Copy unsaved work and quit…", self.recovery_quit_requested.emit)
        self.recovery_quit_button.hide()
        layout.addWidget(self.recovery_quit_button)
        self.advanced_settings_toggle = button("Advanced settings ▸", lambda: None, "ghost")
        self.advanced_settings_toggle.setCheckable(True)
        layout.addWidget(self.advanced_settings_toggle)
        self.advanced_settings = QWidget()
        self.advanced_settings.hide()
        self.advanced_settings_toggle.toggled.connect(self.advanced_settings.setVisible)

    def _runtime_settings(self, body: QWidget) -> QVBoxLayout:
        self.advanced_settings_toggle.toggled.connect(
            lambda expanded: self.advanced_settings_toggle.setText(
                "Advanced settings ▾" if expanded else "Advanced settings ▸"
            )
        )
        advanced_layout = QVBoxLayout(self.advanced_settings)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.endpoint = QLineEdit(self._config.ollama_url)
        form.addRow("Local AI service address", self.endpoint)
        self.coder = QComboBox()
        self.coder.setEditable(True)
        self.coder.addItems(CANDIDATES)
        self.coder.setCurrentText(self._config.coder)
        form.addRow("Coding model", self.coder)
        self.context = QSpinBox()
        self.context.setRange(1024, 32768)
        self.context.setSingleStep(1024)
        self.context.setValue(self._config.context)
        form.addRow("Context size", self.context)
        form.addRow(button("Save advanced settings", self.save_requested.emit))
        advanced_layout.addLayout(form)
        self.explanation_style = QComboBox(body)
        for value, title in STYLE_LABELS.items():
            self.explanation_style.addItem(title, value)
        self.explanation_style.setCurrentIndex(
            self.explanation_style.findData(
                normalize_style(self._settings.get("explanation_style", "guided"))
            )
        )
        return advanced_layout

    def _diagnostics_and_api(self, advanced_layout: QVBoxLayout) -> tuple[QVBoxLayout, QWidget, QHBoxLayout]:
        self.explanation_style.hide()
        advanced_layout.addWidget(label(f"Project folder: {self._config.project_root}", "muted"))
        advanced_layout.addWidget(
            button(
                "Open saved data folder",
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._config.home))),
            )
        )
        advanced_layout.addWidget(button("Choose optional tools runtime…", self.runtime_requested.emit))
        self.readiness_diagnostics = QPlainTextEdit()
        self.readiness_diagnostics.setReadOnly(True)
        self.readiness_diagnostics.setMaximumHeight(140)
        self.readiness_diagnostics.setPlaceholderText("Website readiness details appear here after a check.")
        advanced_layout.addWidget(self.readiness_diagnostics)
        if not preview.active():
            advanced_layout.addWidget(button("Install a verified update…", self.install_requested.emit))
            advanced_layout.addWidget(
                button("Return to the previous app version…", self.rollback_requested.emit)
            )
        api_toggle = button("One-time API requests ▸", lambda: None, "ghost")
        api_toggle.setCheckable(True)
        advanced_layout.addWidget(api_toggle)
        api_options = QWidget()
        api_options.hide()
        api_toggle.toggled.connect(api_options.setVisible)
        api_layout = QVBoxLayout(api_options)
        api_layout.setContentsMargins(0, 0, 0, 0)
        api_layout.addWidget(label("One-time GitHub / Supabase reads · off at startup", "muted"))
        controls = QHBoxLayout()
        self.provider = QComboBox()
        self.provider.addItems(["github", "supabase"])
        controls.addWidget(self.provider)
        self.enable_network = QCheckBox("Enable selected provider")
        return api_layout, api_options, controls

    def _api_credentials(
        self,
        advanced_layout: QVBoxLayout,
        api_layout: QVBoxLayout,
        api_options: QWidget,
        controls: QHBoxLayout,
        layout: QVBoxLayout,
    ) -> None:
        controls.addWidget(self.enable_network)
        api_layout.addLayout(controls)
        self.network_url = QLineEdit()
        self.network_url.setPlaceholderText("https://api.github.com/repos/owner/repository")
        api_layout.addWidget(self.network_url)
        self.network_key = QLineEdit()
        self.network_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.network_key.setPlaceholderText("Supabase publishable key (not saved)")
        api_layout.addWidget(self.network_key)
        self.network_bearer = QLineEdit()
        self.network_bearer.setEchoMode(QLineEdit.EchoMode.Password)
        self.network_bearer.setPlaceholderText("Optional user access token (not saved)")
        api_layout.addWidget(self.network_bearer)
        api_layout.addWidget(button("Confirm one GET request…", self.network_requested.emit))
        self.network_output = QPlainTextEdit()
        self.network_output.setReadOnly(True)
        self.network_output.setMaximumHeight(180)
        api_layout.addWidget(self.network_output)
        advanced_layout.addWidget(api_options)
        layout.addWidget(self.advanced_settings)
        layout.addStretch()
