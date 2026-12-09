"""Focused Sites presentation adapter; state remains on its owning view."""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QPixmap, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.site_formatting import _label, _value

if TYPE_CHECKING:
    from local_foundry.sites_ui import SitesPage

DESKTOP_VIEWPORT_WIDTH = 1280
PHONE_VIEWPORT_WIDTH = 390
MAX_IMAGE_PIXELS = 16000000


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


class SitePreviewAdapter:
    METHODS = (
        "_expand_image",
        "_choose_viewport",
        "_reset_preview",
        "set_preview",
        "set_preview_image",
        "show_preview_unavailable",
        "_render_image",
    )

    def __init__(self, page: SitesPage) -> None:
        self.page = page

    def _expand_image(self) -> None:
        page = self.page
        if page._pixmap is None or page._image_width != page._preview_width:
            return
        if page._expanded is not None:
            page._expanded.close()
            page._expanded.deleteLater()
        page._expanded = ScreenshotDialog(page._pixmap, page.preview_caption.text(), page)
        page._expanded.show()
        page._expanded.raise_()

    def _choose_viewport(self, width: int) -> None:
        page = self.page
        if width not in (PHONE_VIEWPORT_WIDTH, DESKTOP_VIEWPORT_WIDTH) or page._busy:
            return
        page._preview_width = width
        page.desktop_button.setChecked(width == DESKTOP_VIEWPORT_WIDTH)
        page.phone_button.setChecked(width == PHONE_VIEWPORT_WIDTH)
        page._render_image()
        page.viewport_changed.emit(width)

    def _reset_preview(self) -> None:
        page = self.page
        page._preview_url = ""
        page._pixmap = None
        page._image_width = None
        page.preview_image.clear()
        page.preview_scroll.setWidgetResizable(True)
        page.preview_image.setMinimumSize(0, 100)
        page.preview_image.setMaximumSize(16777215, 16777215)
        page.preview_image.setText(
            "Open a saved version to preview it."
            if page._versions()
            else "Your saved site preview will appear here.\n\nDescribe what you want below to begin."
        )
        page.preview_caption.setText("Saved screenshot · no public link yet")

    def set_preview(self, url: str) -> None:
        page = self.page
        if not url:
            page._preview_url = ""
            return
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme == "http"
                and parsed.hostname is not None
                and ipaddress.ip_address(parsed.hostname).is_loopback
                and (parsed.port is not None)
                and (not parsed.username)
                and (not parsed.password)
                and (not parsed.query)
                and (not parsed.fragment)
            )
        except ValueError:
            valid = False
        if not valid:
            page.show_error("Only the local site preview can be opened here.")
            return
        page._preview_url = url
        page.preview_caption.setText("Saved screenshot · local browser preview ready · not published")

    def set_preview_image(self, path: str | Path, viewport_width: int | None = None) -> None:
        page = self.page
        try:
            source = Path(path)
            if not source.is_file() or source.is_symlink() or source.stat().st_size > 10 * 1024 * 1024:
                raise ValueError("Preview image unavailable")
            reader = page._image_reader(str(source))
            size = reader.size()
            if size.width() <= 0 or size.height() <= 0 or size.width() * size.height() > MAX_IMAGE_PIXELS:
                raise ValueError("Preview image exceeded the display limit")
            pixmap = QPixmap.fromImage(reader.read())
            if pixmap.isNull():
                raise ValueError("Preview image unavailable")
        except (OSError, ValueError):
            page._reset_preview()
            page.show_error(
                "The preview image could not be loaded. You can still open the saved local preview."
            )
            return
        page._pixmap = pixmap
        page._image_width = (
            viewport_width
            if viewport_width in (PHONE_VIEWPORT_WIDTH, DESKTOP_VIEWPORT_WIDTH)
            else DESKTOP_VIEWPORT_WIDTH
        )
        page._render_image()
        page._sync_controls()

    def show_preview_unavailable(self, message: str) -> None:
        page = self.page
        if page._pixmap is None or page._image_width != page._preview_width:
            page._pixmap = None
            page._image_width = None
            page.preview_image.clear()
            page.preview_scroll.setWidgetResizable(True)
            page.preview_image.setMinimumSize(0, 100)
            page.preview_image.setMaximumSize(16777215, 16777215)
            page.preview_image.setText(
                "No saved screenshot for this size. Use Open preview to view the site."
            )
        page.preview_caption.setText(
            _value(message, 300) or "Screenshot unavailable · local preview is still available"
        )
        page._sync_controls()

    def _render_image(self, *_: int) -> None:
        page = self.page
        if page._pixmap is None:
            return
        if page._image_width != page._preview_width:
            page.preview_image.clear()
            page.preview_image.setText(
                "Preparing phone preview…"
                if page._preview_width == PHONE_VIEWPORT_WIDTH
                else "Preparing desktop preview…"
            )
            page.preview_scroll.setWidgetResizable(True)
            page.preview_image.setMinimumSize(0, 100)
            page.preview_image.setMaximumSize(16777215, 16777215)
            page._sync_controls()
            return
        _display_image(
            page.preview_scroll,
            page.preview_image,
            page._pixmap,
            page.image_mode.currentIndex() == 1,
            fit_width=True,
        )
        page.preview_caption.setText(
            (
                "Phone preview · saved screenshot · 390 px"
                if page._preview_width == PHONE_VIEWPORT_WIDTH
                else "Desktop preview · saved screenshot · 1280 px"
            )
            + " · not published"
        )
