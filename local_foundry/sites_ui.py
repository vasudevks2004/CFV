"""Native Sites page composed from bounded construction and presentation components."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, QObject, Signal
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QWidget,
)

from local_foundry.ui.site_errors import build_check_reason, check_details
from local_foundry.ui.site_feedback import SiteFeedbackAdapter
from local_foundry.ui.site_formatting import _local_date, _value
from local_foundry.ui.site_layout import build_sites
from local_foundry.ui.site_preview import ScreenshotDialog, SitePreviewAdapter, _display_image
from local_foundry.ui.site_selection import SiteSelectionAdapter
from local_foundry.ui.site_submission import SiteSubmissionAdapter

__all__ = ["SitesPage", "ScreenshotDialog", "_local_date", "_display_image", "QLabel", "QImageReader"]


class SitesPage(QWidget):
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
    activity: QPlainTextEdit
    checks: QPlainTextEdit
    description: QLabel
    desktop_button: QPushButton
    details_button: QPushButton
    details_dialog: QDialog
    expand_button: QPushButton
    export_button: QPushButton
    gallery: QListWidget
    gallery_empty: QLabel
    gallery_widget: QWidget
    image_mode: QComboBox
    local_note: QLabel
    name: QLineEdit
    new_button: QPushButton
    next_step: QLabel
    phone_button: QPushButton
    preview_button: QPushButton
    preview_caption: QLabel
    preview_image: QLabel
    preview_scroll: QScrollArea
    problem: QLabel
    prompt: QPlainTextEdit
    readiness_label: QLabel
    recover_button: QPushButton
    recovery_actions: QWidget
    restore_button: QPushButton
    retry_checks_button: QPushButton
    retry_connection_button: QPushButton
    search: QLineEdit
    setup_tools_button: QPushButton
    site_title: QLabel
    splitter: QSplitter
    state: QLabel
    stop_button: QPushButton
    submit_button: QPushButton
    tabs: QTabWidget
    version_actions: QWidget
    version_controls: QWidget
    version_picker: QComboBox
    versions_list: QListWidget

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
        self._handlers: dict[str, Callable[..., Any]] = {}
        selection_adapter = SiteSelectionAdapter(self)
        for name in selection_adapter.METHODS:
            self._handlers[name] = getattr(selection_adapter, name)
        submission_adapter = SiteSubmissionAdapter(self)
        for name in submission_adapter.METHODS:
            self._handlers[name] = getattr(submission_adapter, name)
        feedback_adapter = SiteFeedbackAdapter(self)
        for name in feedback_adapter.METHODS:
            self._handlers[name] = getattr(feedback_adapter, name)
        preview_adapter = SitePreviewAdapter(self)
        for name in preview_adapter.METHODS:
            self._handlers[name] = getattr(preview_adapter, name)
        build_sites(self)
        self.set_site(None)

    @property
    def site_id(self) -> str:
        return _value(self._site.get("id"), 64) if self._site else ""

    @property
    def viewport_width(self) -> int:
        return self._preview_width

    def selected_version_id(self) -> str:
        return _value(self.version_picker.currentData(), 64)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.preview_scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._render_image()
        return super().eventFilter(watched, event)

    _build_check_reason = staticmethod(build_check_reason)
    _check_details = staticmethod(check_details)

    def _image_reader(self, path: str) -> QImageReader:
        return QImageReader(path)

    def __getattr__(self, name: str) -> Any:
        handlers = self.__dict__.get("_handlers", {})
        if name in handlers:
            return handlers[name]
        raise AttributeError(name)
