"""Sites workspace controls. Generated code is previewed in a separate browser."""

from __future__ import annotations

import ast
import ipaddress
import json
from collections.abc import Callable
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QImageReader, QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from local_foundry.feature_readiness import safe_infrastructure_message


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


class ScreenshotDialog(QDialog):
    """An inert, bounded image viewer. It never loads HTML or image URLs."""

    def __init__(self, pixmap: QPixmap, caption: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Saved screenshot")
        self.setAccessibleName("Expanded saved website screenshot")
        self.setMinimumSize(440, 320)
        self._pixmap = pixmap
        layout = QVBoxLayout(self)
        heading = QHBoxLayout()
        heading.addWidget(_label(caption, "componentTitle"), 1)
        self.zoom = QComboBox()
        self.zoom.addItems(["Fit", "Actual size"])
        self.zoom.setAccessibleName("Screenshot display size")
        self.zoom.currentIndexChanged.connect(self._render)
        heading.addWidget(self.zoom)
        layout.addLayout(heading)
        layout.addWidget(_label("Saved image only. Use Open preview to test the interactive page.", "muted"))
        self.image_scroll = QScrollArea()
        self.image_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.image_scroll.viewport().installEventFilter(self)
        self.image = _label("")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setAccessibleName("Saved website screenshot")
        self.image_scroll.setWidget(self.image)
        layout.addWidget(self.image_scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        screen = self.screen()
        available = screen.availableGeometry() if screen else self.geometry()
        self.resize(min(1100, max(440, available.width() - 80)), min(800, max(320, available.height() - 80)))

    def _render(self, *_: int) -> None:
        _display_image(self.image_scroll, self.image, self._pixmap, self.zoom.currentIndex() == 1)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._render()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.image_scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._render()
        return super().eventFilter(watched, event)


def _display_image(
    scroll: QScrollArea, label: QLabel, pixmap: QPixmap, actual: bool, fit_width: bool = False
) -> None:
    scroll.setWidgetResizable(not (actual or fit_width))
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    label.setMinimumSize(0, 0)
    label.setMaximumSize(16777215, 16777215)
    if actual:
        label.setFixedSize(pixmap.size())
        label.setPixmap(pixmap)
    elif fit_width:
        scaled = pixmap.scaledToWidth(
            max(1, scroll.viewport().width() - 12), Qt.TransformationMode.SmoothTransformation
        )
        label.setFixedSize(scaled.size())
        label.setPixmap(scaled)
    else:
        size = scroll.viewport().size() - QSize(12, 12)
        size = QSize(max(1, size.width()), max(1, size.height()))
        label.setPixmap(
            pixmap.scaled(
                size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        )


class SitesPage(QWidget):
    """Selection/draft UI; the owning window performs every operation.

    ``detach_gallery()`` returns ``gallery_widget`` for a contextual app sidebar.
    Without that call the same widget remains in this page for standalone use.
    ``set_readiness`` accepts independent generation/tool availability; None means
    unknown. Only known unavailability blocks submission, never draft editing.
    Recovery signals request explicit actions and never submit drafts themselves.
    """

    create_requested = Signal(str, str)
    revise_requested = Signal(str, str)
    open_requested = Signal(str)
    preview_requested = Signal(str, str)
    export_requested = Signal(str, str)
    restore_requested = Signal(str, str)
    stop_requested = Signal()
    draft_changed = Signal(str, str)
    viewport_changed = Signal(int)
    retry_connection_requested = Signal()
    setup_tools_requested = Signal()
    retry_checks_requested = Signal(str, str)
    recover_request_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sitesPage")
        self._site: dict | None = None
        self._sites: list[dict] = []
        self._drafts: dict[str, str] = {}
        self._busy = False
        self._loading = False
        self._pending_site = ""
        self._submitted: tuple[str, str] | None = None
        self._preview_url = ""
        self._preview_width = 1280
        self._image_width: int | None = None
        self._pixmap: QPixmap | None = None
        self._generation_ready: bool | None = None
        self._tools_ready: bool | None = None
        self._failure = False
        self._recovery_options: tuple[bool, bool] | None = None
        self._expanded: ScreenshotDialog | None = None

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
        self.version_picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.version_picker.currentIndexChanged.connect(self._version_changed)
        version_row.addWidget(self.version_picker, 1)
        detail.addWidget(self.version_controls)

        preview_panel = QFrame()
        preview_panel.setObjectName("setupCard")
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(10, 10, 10, 10)
        preview_layout.setSpacing(6)
        preview_toolbar = QHBoxLayout()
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

        # Occasional project actions live together in a details window.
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
        self.set_site(None)

    def detach_gallery(self) -> QWidget:
        """Move this widget into the app's contextual sidebar; drafts stay here."""
        self.gallery_widget.setParent(None)
        self.gallery_widget.setMinimumWidth(0)
        self.gallery_widget.setMaximumWidth(16777215)
        layout = self.gallery_widget.layout()
        if layout is not None:
            layout.setContentsMargins(0, 0, 0, 0)
        return self.gallery_widget

    def set_readiness(
        self, generation: bool | None = None, tools: bool | None = None, detail: str = ""
    ) -> None:
        """Show independently observed model and tool readiness, without probing."""
        self._generation_ready = generation if isinstance(generation, bool) else None
        self._tools_ready = tools if isinstance(tools, bool) else None
        labels = {True: "Ready", False: "Unavailable", None: "Not checked"}
        self.readiness_label.setText(
            "Site generation: "
            + labels[self._generation_ready]
            + " · Website tools: "
            + labels[self._tools_ready]
        )
        self.readiness_label.setToolTip(_tooltip(_value(detail, 1600)))
        self.retry_connection_button.setVisible(self._generation_ready is False)
        self.setup_tools_button.setVisible(self._tools_ready is False)
        self._show_next_step()
        self._sync_controls()

    def _open_details(self) -> None:
        self.details_dialog.show()
        self.details_dialog.raise_()
        self.details_dialog.activateWindow()

    def set_recovery_options(self, can_retry_checks: bool, can_recover_request: bool) -> None:
        """Use the owning service's observed recovery capabilities for this site."""
        self._recovery_options = (bool(can_retry_checks), bool(can_recover_request))
        self._sync_controls()

    def _expand_image(self) -> None:
        if self._pixmap is None or self._image_width != self._preview_width:
            return
        if self._expanded is not None:
            self._expanded.close()
            self._expanded.deleteLater()
        self._expanded = ScreenshotDialog(self._pixmap, self.preview_caption.text(), self)
        self._expanded.show()
        self._expanded.raise_()

    def _request_checks(self) -> None:
        if self.retry_checks_button.isEnabled():
            self.retry_checks_requested.emit(self.site_id, self.selected_version_id())

    def _request_recovery(self) -> None:
        if self.recover_button.isEnabled():
            self.recover_request_requested.emit(self.site_id)

    @property
    def site_id(self) -> str:
        return _value(self._site.get("id"), 64) if self._site else ""

    @property
    def viewport_width(self) -> int:
        return self._preview_width

    def selected_version_id(self) -> str:
        return _value(self.version_picker.currentData(), 64)

    def set_sites(self, values: list[dict]) -> None:
        self._sites = [dict(value) for value in values[:200] if isinstance(value, dict) and value.get("id")]
        self._render_gallery()

    def _render_gallery(self, *_: str) -> None:
        query = self.search.text().strip().casefold()
        self.gallery.blockSignals(True)
        self.gallery.clear()
        for site in self._sites:
            title = _value(site.get("title"), 100) or "Untitled site"
            description = _value(site.get("description"), 1000)
            if query and query not in (title + " " + description).casefold():
                continue
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, _value(site["id"], 64))
            item.setToolTip(_tooltip(title))
            item.setSizeHint(QSize(150, 38))
            self.gallery.addItem(item)
            if item.data(Qt.ItemDataRole.UserRole) == self.site_id:
                self.gallery.setCurrentItem(item)
        self.gallery.blockSignals(False)
        self.gallery_empty.setText("No matching sites." if query else "Your saved sites will appear here.")
        self.gallery_empty.setVisible(self.gallery.count() == 0)

    def _open_selected(self, item: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if item is None or self._busy:
            return
        identifier = _value(item.data(Qt.ItemDataRole.UserRole), 64)
        if identifier == self.site_id:
            return
        self._remember_draft()
        self._pending_site = identifier
        self._sync_controls()
        self.open_requested.emit(identifier)

    def new_site(self) -> None:
        if self._busy:
            return
        self.set_site(None)
        self.gallery.blockSignals(True)
        self.gallery.setCurrentRow(-1)
        self.gallery.blockSignals(False)
        self.prompt.setFocus()

    def set_site(self, site: dict | None) -> None:
        previous_id = self.site_id
        previous_version = _value(self._site.get("current_version_id"), 64) if self._site else ""
        previous_versions = {_value(value.get("id"), 64) for value in self._versions()}
        selected_version = self.selected_version_id()
        self._remember_draft()
        self._site = dict(site) if isinstance(site, dict) else None
        if self.site_id != previous_id:
            self._recovery_options = None
        self._pending_site = ""
        current_version = _value(self._site.get("current_version_id"), 64) if self._site else ""
        adopting_creation = bool(
            self._submitted and self._submitted[0] == "" and not previous_id and self.site_id
        )
        if adopting_creation:
            assert self._submitted is not None  # noqa: S101 -- Creation branch invariant.
            self._drafts.setdefault(self.site_id, self._drafts.get("", ""))
            self.draft_changed.emit(self.site_id, self._drafts[self.site_id])
            self._drafts[""] = ""
            self.draft_changed.emit("", "")
            self.name.clear()
            self._submitted = (self.site_id, self._submitted[1])
        new_version = (
            current_version
            and current_version not in previous_versions
            and (previous_id == self.site_id or adopting_creation)
        )
        if (
            self._submitted
            and self._submitted[0] == self.site_id
            and new_version
            and self._drafts.get(self.site_id, "") == self._submitted[1]
        ):
            self._drafts[self.site_id] = ""
            self.draft_changed.emit(self.site_id, "")
            self._submitted = None
        self._loading = True
        self.prompt.setPlainText(self._drafts.get(self.site_id, ""))
        self._loading = False
        self.name.setVisible(self._site is None)
        title = _value(self._site.get("title"), 100) if self._site else "Create a site"
        self.site_title.setText(" ".join(title.splitlines()))
        self.site_title.setToolTip(_tooltip(title))
        self.description.setText(
            _value(self._site.get("description"), 240)
            if self._site
            else "Describe a website or a small interactive page. Build, preview and revise it here."
        )
        self.description.setToolTip(_tooltip(self.description.text()))
        self.prompt.setPlaceholderText(
            "Describe what you want to change…" if self._site else "Describe the site you want to build…"
        )
        self.submit_button.setText("Apply changes" if self._site else "Create site")
        self.version_picker.blockSignals(True)
        self.version_picker.clear()
        self.versions_list.blockSignals(True)
        self.versions_list.clear()
        versions = self._versions()
        for number, version in reversed(list(enumerate(versions, 1))):
            identifier = _value(version.get("id"), 64)
            date = _local_date(version.get("created_at"))
            current = identifier == current_version
            title = f"Version {number}" + (" · Current" if current else "")
            self.version_picker.addItem(title, identifier)
            checks = "Checks passed" if version.get("checks_passed") is True else "Not verified"
            item = QListWidgetItem(title + "\n" + (date + " · " if date else "") + checks)
            item.setData(Qt.ItemDataRole.UserRole, identifier)
            item.setSizeHint(QSize(150, 62))
            item.setToolTip(_tooltip(_value(version.get("summary") or version.get("prompt"), 500)))
            self.versions_list.addItem(item)
        if not versions:
            self.version_picker.addItem("No checked versions", "")
        wanted = (
            current_version
            if previous_id != self.site_id or current_version != previous_version
            else selected_version
        )
        index = self.version_picker.findData(wanted or current_version)
        self.version_picker.setCurrentIndex(max(0, index))
        self.version_picker.blockSignals(False)
        self.versions_list.blockSignals(False)
        self.version_controls.setVisible(True)
        self.version_actions.setVisible(bool(versions))
        self.problem.hide()
        if previous_id != self.site_id or selected_version != self.selected_version_id():
            self._reset_preview()
        self._render_gallery()
        self._show_site_state()
        self._show_checks()
        self._sync_controls()

    def _versions(self) -> list[dict]:
        values = self._site.get("versions", []) if self._site else []
        if not isinstance(values, list):
            return []
        return [dict(value) for value in values[:200] if isinstance(value, dict) and value.get("id")]

    def _selected_version(self) -> dict | None:
        selected = self.selected_version_id()
        return next((value for value in self._versions() if _value(value.get("id"), 64) == selected), None)

    def _version_changed(self, *_: int) -> None:
        self._reset_preview()
        self._show_checks()
        self._sync_controls()

    def _show_checks(self) -> None:
        sections: list[str] = []
        attempt = self._site.get("last_attempt") if self._site else None
        if isinstance(attempt, dict):
            status = {
                "building": "in progress",
                "ready": "completed",
                "failed": "failed",
                "stopped": "stopped",
            }.get(_value(attempt.get("status"), 40), "not completed")
            text = "Latest build · " + status + "\n" + self._check_details(attempt.get("checks"))
            if attempt.get("error"):
                text += "\n" + _value(attempt["error"], 2000)
            sections.append(text)
        version = self._selected_version()
        if version:
            sections.append(
                self.version_picker.currentText() + "\n" + self._check_details(version.get("checks"))
            )
        self.checks.setPlainText("\n\n".join(sections) or "No completed website checks yet.")

    @staticmethod
    def _check_details(report: object) -> str:
        if not isinstance(report, dict):
            return "No saved check details yet."
        lines = ["Checks passed." if report.get("passed") is True else "Checks have not all passed."]
        labels = {
            "static": "Local files and links",
            "js_policy": "Local code rules",
            "js_syntax": "JavaScript syntax",
            "js_types": "JavaScript types",
            "html_lint": "HTML structure",
            "css_lint": "CSS styles",
            "browser": "Desktop browser",
            "browser_phone": "Phone layout",
        }
        checks = report.get("checks")
        if isinstance(checks, dict):
            for name, passed in list(checks.items())[:12]:
                title = labels.get(name, _value(name, 60).replace("_", " ").capitalize())
                lines.append(title + ": " + ("Passed" if passed is True else "Not passed"))
        errors = report.get("errors")
        if isinstance(errors, list):
            lines.extend(_value(error, 1200) for error in errors[:8])
        return "\n".join(lines)

    def _history_selected(self, item: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if item is None:
            return
        index = self.version_picker.findData(item.data(Qt.ItemDataRole.UserRole))
        if index >= 0:
            self.version_picker.setCurrentIndex(index)

    def set_draft(self, site_id: str, text: str) -> None:
        identifier = _value(site_id, 64)
        # A draft may exceed the submission limit; preserve it until the user edits it.
        self._drafts[identifier] = text if isinstance(text, str) else ""
        if identifier == self.site_id:
            self._loading = True
            self.prompt.setPlainText(self._drafts[identifier])
            self._loading = False

    def _remember_draft(self) -> None:
        if not hasattr(self, "prompt"):
            return
        self._drafts[self.site_id] = self.prompt.toPlainText()

    def _draft_edited(self) -> None:
        if self._loading:
            return
        self._remember_draft()
        self.draft_changed.emit(self.site_id, self.prompt.toPlainText())

    def _submit(self) -> None:
        if self._busy or self._pending_site:
            return
        if self._generation_ready is False or self._tools_ready is False:
            self.show_error(
                "The required AI connection or website tools are unavailable. Your draft is kept."
            )
            return
        prompt = self.prompt.toPlainText().strip()
        if not prompt:
            self.show_error("Describe the site or the change you want first.")
            self.prompt.setFocus()
            return
        if len(prompt) > 8000:
            self.show_error("Keep this request under 8,000 characters. Your draft is still here.")
            return
        self.problem.hide()
        self._submitted = (self.site_id, self.prompt.toPlainText())
        if self.site_id:
            self.revise_requested.emit(self.site_id, prompt)
        else:
            title = self.name.text().strip() or prompt.splitlines()[0][:64]
            self.create_requested.emit(title, prompt)

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self.stop_button.setVisible(self._busy)
        self.stop_button.setEnabled(self._busy)
        if not self._busy:
            self._show_site_state()
        self._show_next_step()
        self._sync_controls()

    def _sync_controls(self) -> None:
        ready = not self._busy and not self._pending_site
        version = self._selected_version()
        checked = bool(version and version.get("checks_passed") is True)
        self.new_button.setEnabled(not self._busy)
        self.gallery.setEnabled(not self._busy)
        self.search.setEnabled(not self._busy)
        self.submit_button.setEnabled(
            ready and self._generation_ready is not False and self._tools_ready is not False
        )
        self.name.setEnabled(ready)
        self.version_picker.setEnabled(ready and bool(self._versions()))
        self.versions_list.setEnabled(ready)
        self.preview_button.setEnabled(ready and checked)
        self.export_button.setEnabled(ready and checked)
        current = _value(self._site.get("current_version_id"), 64) if self._site else ""
        self.restore_button.setEnabled(ready and checked and self.selected_version_id() != current)
        self.desktop_button.setEnabled(ready and checked)
        self.phone_button.setEnabled(ready and checked)
        image_available = self._pixmap is not None and self._image_width == self._preview_width
        self.image_mode.setEnabled(image_available)
        self.expand_button.setEnabled(image_available)
        self.details_button.setEnabled(bool(self._site or self.activity.toPlainText()))
        can_check, can_recover = self._recovery_options or (bool(self.site_id), bool(self.site_id))
        self.recovery_actions.setVisible(self._failure and bool(self.site_id) and (can_check or can_recover))
        self.retry_checks_button.setVisible(can_check)
        self.recover_button.setVisible(can_recover)
        self.retry_checks_button.setEnabled(
            ready and bool(self.site_id) and can_check and self._tools_ready is not False
        )
        self.recover_button.setEnabled(ready and bool(self.site_id) and can_recover)
        self.retry_connection_button.setEnabled(ready)
        self.setup_tools_button.setEnabled(ready)

    def _show_site_state(self) -> None:
        status = _value(self._site.get("status"), 40) if self._site else "draft"
        labels = {
            "ready": "Checked local version",
            "checked": "Checked local version",
            "building": "Building…",
            "working": "Building…",
            "failed": "Last build failed",
            "stopped": "Build stopped",
            "finished": "Build finished",
        }
        self.state.setText(labels.get(status, "Local draft"))
        self._failure = status in ("failed", "stopped")
        self._show_next_step()

    def _show_next_step(self) -> None:
        if self._busy:
            text = "Working on your request. You can write your next change below."
        elif self._generation_ready is False:
            text = "Retry the local AI connection to create or change a site. Your draft is kept."
        elif self._tools_ready is False:
            text = "Set up the website tools before creating or checking a site. Your draft is kept."
        elif self._failure:
            text = "Your request is kept. Recover it to review, or retry checks on saved files."
            if self._selected_version():
                text += " The previous saved version is still available."
        elif self._selected_version():
            text = "Saved locally. Open preview to try it, or describe your next change below."
        else:
            text = "Describe your site below to create local website files."
        self.next_step.setText(text)

    def show_event(self, event: dict) -> None:
        if not isinstance(event, dict):
            return
        identifier = _value(event.get("site_id"), 64)
        if identifier and identifier != self.site_id:
            return
        kind = _value(event.get("kind"), 40)
        text = _value(event.get("text"), 2000)
        if kind == "site_status":
            return
        if kind == "spec":
            try:
                plan = json.loads(text)
                text = "Plan: " + _value(plan.get("summary"), 600)
            except (ValueError, TypeError, AttributeError):
                text = "Website plan prepared."
        elif kind == "tests":
            try:
                result = json.loads(text)
                text = (
                    "Website checks passed."
                    if result.get("passed") is True
                    else "Some website checks need repairs."
                )
            except (ValueError, TypeError, AttributeError):
                text = "Website checks completed. Details are retained with the project."
        elif kind == "preview":
            text = "Local browser preview is ready."
        if kind == "state":
            state = _value(getattr(event.get("state"), "value", event.get("state")), 40)
            labels = {
                "working": "Building…",
                "waiting": "Needs attention",
                "finished": "Build finished",
                "failed": "Build failed",
                "stopped": "Build stopped",
                "idle": "Local draft",
            }
            self.state.setText(labels.get(state, "Local draft"))
            self._failure = state in ("failed", "stopped")
            self._show_next_step()
        if text:
            self.activity.appendPlainText("Saved a project file" if kind == "file" else text)
        self._sync_controls()

    def show_error(self, message: str) -> None:
        self.problem.setText(
            _value(message, 1200) or "This action could not be completed. Your draft is safe."
        )
        self.problem.show()
        self._pending_site = ""
        self._failure = bool(self.site_id)
        self._show_next_step()
        self._render_gallery()
        self._sync_controls()

    def show_build_error(self, message: str) -> None:
        """Explain a saved check failure without displaying raw checker diagnostics."""
        # A new runtime/storage problem must not be hidden by an older check report.
        infrastructure = safe_infrastructure_message(message)
        if infrastructure:
            self.show_error(infrastructure)
            return
        attempt = self._site.get("last_attempt") if self._site else None
        report = attempt.get("checks") if isinstance(attempt, dict) else None
        reason = self._build_check_reason(report)
        if not reason:
            self.show_error(message)
            return
        text = reason + " Your request and draft are kept."
        current = _value(self._site.get("current_version_id"), 64) if self._site else ""
        if any(
            _value(version.get("id"), 64) == current and version.get("checks_passed") is True
            for version in self._versions()
        ):
            text += " Your previous checked version is still available."
        else:
            text += " This draft has not been saved as a checked version."
        self.show_error(text)

    @staticmethod
    def _build_check_reason(report: object) -> str:
        if not isinstance(report, dict) or report.get("passed") is True:
            return ""
        errors = report.get("errors")
        if not isinstance(errors, list):
            return ""
        first = next((item[:1200] for item in errors[:8] if isinstance(item, str) and item.strip()), "")
        category, separator, detail = first.partition(":")
        if not separator:
            return ""
        category, detail = category.strip(), detail.strip()
        if category == "static":
            # Saved summaries represent the original error list as a Python literal.
            # Parse bounded inert data only; never copy arbitrary diagnostics to the banner.
            if detail.startswith("["):
                try:
                    values = ast.literal_eval(detail)
                except (SyntaxError, ValueError, TypeError, RecursionError):
                    values = None
                detail = (
                    values[0] if isinstance(values, list) and values and isinstance(values[0], str) else ""
                )
            if detail.startswith("Broken link: "):
                asset = detail.removeprefix("Broken link: ").strip()
                safe_asset = (
                    0 < len(asset) <= 160
                    and not asset.startswith("/")
                    and not any(character in asset for character in ("\\", ":", "?", "#"))
                    and not any(ord(character) < 32 for character in asset)
                    and all(part not in ("", ".", "..") for part in asset.split("/"))
                )
                missing = (
                    f"The draft links to a missing local file: {asset}."
                    if safe_asset
                    else ("The draft links to a file that is not available locally.")
                )
                return missing + " Replace the missing asset with a clearly labelled placeholder."
            if detail.startswith("Missing anchor: "):
                return (
                    "A page navigation link points to a section that does not exist. "
                    "Repair the link or section."
                )
            if detail.startswith(("External resource is not offline:", "External host is not offline:")):
                return (
                    "The draft uses an external resource. Replace it with local "
                    "content or a labelled placeholder."
                )
        labels = {
            "static": "Local files or navigation links need repair.",
            "js_policy": "The generated code uses features that are not allowed in a local site.",
            "js_syntax": "The page has a JavaScript syntax error that needs repair.",
            "js_types": "The page has a JavaScript code error that needs repair.",
            "html_lint": "The page’s HTML structure needs repair.",
            "css_lint": "The page’s styles need repair.",
            "browser": "The page did not pass its desktop browser checks.",
            "browser_phone": "The page did not pass its phone layout checks.",
        }
        return labels.get(category, "")

    def submission_failed(self, message: str) -> None:
        self._submitted = None
        self.show_error(message)

    def _request_preview(self) -> None:
        if self.preview_button.isEnabled():
            self.preview_requested.emit(self.site_id, self.selected_version_id())

    def _request_export(self) -> None:
        if self.export_button.isEnabled():
            self.export_requested.emit(self.site_id, self.selected_version_id())

    def _request_restore(self) -> None:
        if self.restore_button.isEnabled():
            self.restore_requested.emit(self.site_id, self.selected_version_id())

    def _choose_viewport(self, width: int) -> None:
        if width not in (390, 1280) or self._busy:
            return
        self._preview_width = width
        self.desktop_button.setChecked(width == 1280)
        self.phone_button.setChecked(width == 390)
        self._render_image()
        self.viewport_changed.emit(width)

    def _reset_preview(self) -> None:
        self._preview_url = ""
        self._pixmap = None
        self._image_width = None
        self.preview_image.clear()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_image.setMinimumSize(0, 100)
        self.preview_image.setMaximumSize(16777215, 16777215)
        self.preview_image.setText(
            "Open a saved version to preview it."
            if self._versions()
            else "Your saved site preview will appear here.\n\nDescribe what you want below to begin."
        )
        self.preview_caption.setText("Saved screenshot · no public link yet")

    def set_preview(self, url: str) -> None:
        if not url:
            self._preview_url = ""
            return
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme == "http"
                and parsed.hostname is not None
                and ipaddress.ip_address(parsed.hostname).is_loopback
                and parsed.port is not None
                and not parsed.username
                and not parsed.password
                and not parsed.query
                and not parsed.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            self.show_error("Only the local site preview can be opened here.")
            return
        self._preview_url = url
        self.preview_caption.setText("Saved screenshot · local browser preview ready · not published")

    def set_preview_image(self, path: str | Path, viewport_width: int | None = None) -> None:
        try:
            source = Path(path)
            if not source.is_file() or source.is_symlink() or source.stat().st_size > 10 * 1024 * 1024:
                raise ValueError("Preview image unavailable")
            reader = QImageReader(str(source))
            size = reader.size()
            if size.width() <= 0 or size.height() <= 0 or size.width() * size.height() > 16_000_000:
                raise ValueError("Preview image exceeded the display limit")
            pixmap = QPixmap.fromImage(reader.read())
            if pixmap.isNull():
                raise ValueError("Preview image unavailable")
        except (OSError, ValueError):
            self._reset_preview()
            self.show_error(
                "The preview image could not be loaded. You can still open the saved local preview."
            )
            return
        self._pixmap = pixmap
        self._image_width = viewport_width if viewport_width in (390, 1280) else 1280
        self._render_image()
        self._sync_controls()

    def show_preview_unavailable(self, message: str) -> None:
        if self._pixmap is None or self._image_width != self._preview_width:
            self._pixmap = None
            self._image_width = None
            self.preview_image.clear()
            self.preview_scroll.setWidgetResizable(True)
            self.preview_image.setMinimumSize(0, 100)
            self.preview_image.setMaximumSize(16777215, 16777215)
            self.preview_image.setText(
                "No saved screenshot for this size. Use Open preview to view the site."
            )
        self.preview_caption.setText(
            _value(message, 300) or "Screenshot unavailable · local preview is still available"
        )
        self._sync_controls()

    def _render_image(self, *_: int) -> None:
        if self._pixmap is None:
            return
        if self._image_width != self._preview_width:
            self.preview_image.clear()
            self.preview_image.setText(
                "Preparing phone preview…" if self._preview_width == 390 else "Preparing desktop preview…"
            )
            self.preview_scroll.setWidgetResizable(True)
            self.preview_image.setMinimumSize(0, 100)
            self.preview_image.setMaximumSize(16777215, 16777215)
            self._sync_controls()
            return
        _display_image(
            self.preview_scroll,
            self.preview_image,
            self._pixmap,
            self.image_mode.currentIndex() == 1,
            fit_width=True,
        )
        self.preview_caption.setText(
            (
                "Phone preview · saved screenshot · 390 px"
                if self._preview_width == 390
                else "Desktop preview · saved screenshot · 1280 px"
            )
            + " · not published"
        )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.preview_scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._render_image()
        return super().eventFilter(watched, event)
