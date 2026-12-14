"""Bounded native Sites controls; this code never evaluates site source."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.site_formatting import _button, _label

if TYPE_CHECKING:
    from local_foundry.sites_ui import SitesPage


def _site_gallery(self: SitesPage) -> tuple[QVBoxLayout, QWidget]:
    outer = QVBoxLayout(self)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(10)
    self.splitter = QSplitter(Qt.Orientation.Horizontal)
    self.splitter.setChildrenCollapsible(False)
    outer.addWidget(self.splitter, 1)
    gallery_panel = self.gallery_widget = QWidget()
    gallery_panel.setMinimumWidth(150)
    gallery_panel.setMaximumWidth(240)
    gallery = QVBoxLayout(gallery_panel)
    gallery.setContentsMargins(0, 0, 10, 0)
    gallery.setSpacing(8)
    self.new_button = _button("New site", self.new_site, "sidebarButton")
    gallery.addWidget(self.new_button)
    self.search = QLineEdit()
    self.search.setPlaceholderText("Search sites…")
    self.search.setAccessibleName("Search saved sites")
    self.search.setClearButtonEnabled(True)
    self.search.textChanged.connect(self._render_gallery)
    gallery.addWidget(self.search)
    self.gallery_empty = _label("Your saved sites will appear here.", "muted")
    gallery.addWidget(self.gallery_empty)
    self.gallery = QListWidget()
    self.gallery.setObjectName("conversationHistory")
    self.gallery.setAccessibleName("Saved sites")
    self.gallery.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    self.gallery.setTextElideMode(Qt.TextElideMode.ElideRight)
    return gallery, gallery_panel


def _site_identity(
    self: SitesPage, gallery: QVBoxLayout, gallery_panel: QWidget
) -> tuple[QVBoxLayout, QWidget, QHBoxLayout]:
    self.gallery.currentItemChanged.connect(self._open_selected)
    gallery.addWidget(self.gallery, 1)
    gallery.addWidget(_label("Saved on this laptop. Export when you are ready to share.", "muted"))
    self.splitter.addWidget(gallery_panel)
    details = QWidget()
    details.setMinimumWidth(0)
    detail = QVBoxLayout(details)
    detail.setContentsMargins(0, 0, 0, 0)
    detail.setSpacing(8)
    heading = QHBoxLayout()
    self.site_title = _label("Create a site", "title")
    self.site_title.setWordWrap(False)
    self.site_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    heading.addWidget(self.site_title, 1)
    self.state = _label("Local draft", "badge")
    heading.addWidget(self.state)
    detail.addLayout(heading)
    self.description = _label(
        "Describe a website or a small interactive page. Build, preview and revise it here.", "muted"
    )
    self.description.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    self.description.setMaximumHeight(38)
    detail.addWidget(self.description)
    readiness_row = QHBoxLayout()
    readiness_row.setSpacing(6)
    self.readiness_label = _label("Site generation: Not checked · Website tools: Not checked", "muted")
    self.readiness_label.setAccessibleName("Site generation and website tools readiness")
    return detail, details, readiness_row


def _site_version_controls(
    self: SitesPage, detail: QVBoxLayout, readiness_row: QHBoxLayout
) -> tuple[QVBoxLayout, QFrame, QHBoxLayout, QHBoxLayout]:
    readiness_row.addWidget(self.readiness_label, 1)
    self.retry_connection_button = _button("Retry connection", self.retry_connection_requested.emit)
    self.setup_tools_button = _button("Set up tools", self.setup_tools_requested.emit)
    readiness_row.addWidget(self.retry_connection_button)
    readiness_row.addWidget(self.setup_tools_button)
    self.retry_connection_button.hide()
    self.setup_tools_button.hide()
    detail.addLayout(readiness_row)
    self.version_controls = QWidget()
    version_row = QHBoxLayout(self.version_controls)
    version_row.setContentsMargins(0, 0, 0, 0)
    version_row.setSpacing(6)
    self.version_picker = QComboBox()
    self.version_picker.setAccessibleName("Saved site version")
    self.version_picker.setMinimumContentsLength(8)
    self.version_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    self.version_picker.currentIndexChanged.connect(self._version_changed)
    version_row.addWidget(self.version_picker, 1)
    detail.addWidget(self.version_controls)
    preview_panel = QFrame()
    preview_panel.setObjectName("setupCard")
    preview_layout = QVBoxLayout(preview_panel)
    preview_layout.setContentsMargins(10, 10, 10, 10)
    preview_layout.setSpacing(6)
    preview_toolbar = QHBoxLayout()
    return preview_layout, preview_panel, preview_toolbar, version_row


def _site_preview_controls(
    self: SitesPage, preview_layout: QVBoxLayout, preview_toolbar: QHBoxLayout
) -> tuple[QHBoxLayout, QVBoxLayout]:
    preview_toolbar.setSpacing(4)
    self.desktop_button = _button("Desktop", lambda: self._choose_viewport(1280))
    self.phone_button = _button("Phone", lambda: self._choose_viewport(390))
    for control in (self.desktop_button, self.phone_button):
        control.setCheckable(True)
        preview_toolbar.addWidget(control)
    self.desktop_button.setChecked(True)
    preview_toolbar.addStretch()
    self.image_mode = QComboBox()
    self.image_mode.addItems(["Fit width", "Actual size"])
    self.image_mode.setAccessibleName("Saved screenshot display size")
    self.image_mode.currentIndexChanged.connect(self._render_image)
    preview_toolbar.addWidget(self.image_mode)
    self.expand_button = _button("Expand", self._expand_image)
    self.expand_button.setAccessibleName("Expand saved screenshot")
    preview_toolbar.addWidget(self.expand_button)
    preview_layout.addLayout(preview_toolbar)
    self.details_dialog = QDialog(self)
    self.details_dialog.setWindowTitle("Site history and details")
    self.details_dialog.setMinimumSize(400, 360)
    self.details_dialog.resize(700, 540)
    details_layout = QVBoxLayout(self.details_dialog)
    details_layout.addWidget(
        _label("Automated checks help find problems. Inspect the page before sharing.", "muted")
    )
    self.version_actions = QWidget()
    action_row = QHBoxLayout(self.version_actions)
    return action_row, details_layout


def _site_preview_content(self: SitesPage, action_row: QHBoxLayout, preview_layout: QVBoxLayout) -> None:
    action_row.setContentsMargins(0, 0, 0, 0)
    action_row.setSpacing(6)
    self.preview_button = _button("Open preview", self._request_preview)
    self.preview_button.setToolTip("Open this saved version in the separate local browser preview.")
    self.export_button = _button("Export ZIP", self._request_export)
    self.export_button.setToolTip("Export the website files; private project notes are excluded.")
    self.restore_button = _button("Restore version", self._request_restore)
    self.restore_button.setToolTip("Make this saved version current. Every saved version is retained.")
    for control in (self.export_button, self.restore_button):
        action_row.addWidget(control)
    action_row.addStretch()
    self.tabs = QTabWidget()
    self.preview_caption = _label("Saved screenshot · no public link yet", "muted")
    preview_layout.addWidget(self.preview_caption)
    self.preview_scroll = QScrollArea()
    self.preview_scroll.setWidgetResizable(True)
    self.preview_scroll.setFrameShape(QFrame.Shape.NoFrame)
    self.preview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    self.preview_scroll.viewport().installEventFilter(self)
    self.preview_image = _label(
        "Your saved site preview will appear here.\n\nDescribe what you want below to begin.", "muted"
    )
    self.preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.preview_image.setMinimumHeight(100)
    self.preview_image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    self.preview_scroll.setWidget(self.preview_image)
    preview_layout.addWidget(self.preview_scroll, 1)


def _site_history(
    self: SitesPage,
    detail: QVBoxLayout,
    details_layout: QVBoxLayout,
    preview_layout: QVBoxLayout,
    preview_panel: QFrame,
) -> QDialogButtonBox:
    preview_footer = QHBoxLayout()
    preview_footer.addWidget(_label("Saved image · open the preview to try interactions.", "muted"), 1)
    preview_footer.addWidget(self.preview_button)
    preview_layout.addLayout(preview_footer)
    detail.addWidget(preview_panel, 1)
    self.versions_list = QListWidget()
    self.versions_list.setAccessibleName("Site version history")
    self.versions_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    self.versions_list.setTextElideMode(Qt.TextElideMode.ElideRight)
    self.versions_list.currentItemChanged.connect(self._history_selected)
    self.tabs.addTab(self.versions_list, "Versions")
    self.checks = QPlainTextEdit()
    self.checks.setAccessibleName("Website checks")
    self.checks.setReadOnly(True)
    self.checks.document().setMaximumBlockCount(500)
    self.checks.setPlaceholderText("Validation results appear here after a build.")
    self.tabs.addTab(self.checks, "Checks")
    self.activity = QPlainTextEdit()
    self.activity.setAccessibleName("Site build activity")
    self.activity.setReadOnly(True)
    self.activity.document().setMaximumBlockCount(500)
    self.activity.setPlaceholderText("Actual build steps and check results appear here.")
    self.tabs.addTab(self.activity, "Activity")
    details_layout.addWidget(self.tabs, 1)
    details_layout.addWidget(self.version_actions)
    close_details = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close_details.rejected.connect(self.details_dialog.reject)
    return close_details


def _site_recovery_controls(
    self: SitesPage,
    close_details: QDialogButtonBox,
    detail: QVBoxLayout,
    details_layout: QVBoxLayout,
    version_row: QHBoxLayout,
) -> tuple[QVBoxLayout, QFrame]:
    details_layout.addWidget(close_details)
    self.details_button = _button("History && details", self._open_details)
    self.details_button.setAccessibleName("Site history and details")
    version_row.addWidget(self.details_button)
    self.next_step = _label("Describe your site below to begin.", "muted")
    self.next_step.setAccessibleName("Next site action")
    detail.addWidget(self.next_step)
    self.problem = _label("", "problem")
    self.problem.hide()
    detail.addWidget(self.problem)
    self.recovery_actions = QWidget()
    recovery_row = QHBoxLayout(self.recovery_actions)
    recovery_row.setContentsMargins(0, 0, 0, 0)
    self.retry_checks_button = _button("Retry last checks", self._request_checks)
    self.recover_button = _button("Recover request", self._request_recovery)
    recovery_row.addWidget(self.retry_checks_button)
    recovery_row.addWidget(self.recover_button)
    recovery_row.addStretch()
    detail.addWidget(self.recovery_actions)
    self.recovery_actions.hide()
    request_card = QFrame()
    request_card.setObjectName("composerCard")
    request = QVBoxLayout(request_card)
    request.setContentsMargins(10, 8, 10, 8)
    request.setSpacing(6)
    self.name = QLineEdit()
    self.name.setAccessibleName("New site name")
    return request, request_card


def _site_request(
    self: SitesPage, detail: QVBoxLayout, details: QWidget, request: QVBoxLayout, request_card: QFrame
) -> None:
    self.name.setPlaceholderText("Site name (optional)")
    self.name.setMaxLength(80)
    request.addWidget(self.name)
    self.prompt = QPlainTextEdit()
    self.prompt.setAccessibleName("Site request")
    self.prompt.setPlaceholderText("Describe the site you want to build…")
    self.prompt.setMinimumHeight(54)
    self.prompt.setMaximumHeight(72)
    self.prompt.textChanged.connect(self._draft_edited)
    request.addWidget(self.prompt)
    submit_row = QHBoxLayout()
    self.local_note = _label("Saved on this laptop · publishing is separate", "muted")
    submit_row.addWidget(self.local_note, 1)
    self.stop_button = _button("Stop", self.stop_requested.emit, "stop")
    self.stop_button.hide()
    submit_row.addWidget(self.stop_button)
    self.submit_button = _button("Create site", self._submit, "primary")
    submit_row.addWidget(self.submit_button)
    request.addLayout(submit_row)
    detail.addWidget(request_card)
    self.splitter.addWidget(details)
    self.splitter.setStretchFactor(0, 0)
    self.splitter.setStretchFactor(1, 1)
    self.splitter.setSizes([180, 700])


def build_sites(page: SitesPage) -> None:
    gallery, gallery_panel = _site_gallery(page)
    detail, details, readiness_row = _site_identity(page, gallery, gallery_panel)
    preview_layout, preview_panel, preview_toolbar, version_row = _site_version_controls(
        page, detail, readiness_row
    )
    action_row, details_layout = _site_preview_controls(page, preview_layout, preview_toolbar)
    _site_preview_content(page, action_row, preview_layout)
    close_details = _site_history(page, detail, details_layout, preview_layout, preview_panel)
    request, request_card = _site_recovery_controls(page, close_details, detail, details_layout, version_row)
    _site_request(page, detail, details, request, request_card)
