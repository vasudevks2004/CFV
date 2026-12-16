"""The uploaded LocalMind design rendered without its exporter scripts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import QEventLoop, QFile, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from local_foundry.theme import ASSETS

_DOCS = frozenset(
    f"{page}-{theme}"
    for page in ("home", "chat", "work", "sites", "dot")
    for theme in ("light", "dark")
) | {"logo"}


class _BlockUnapproved(QWebEngineUrlRequestInterceptor):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.document = QUrl()

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl()
        if info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame:
            info.block(url != self.document)
        else:
            info.block(
                url.scheme() != "data"
                or info.resourceType() != QWebEngineUrlRequestInfo.ResourceType.ResourceTypeFont
                or not url.toString().startswith("data:font/woff2;base64,")
            )


class _SealedPage(QWebEnginePage):
    def __init__(self, profile, guard, parent):
        super().__init__(profile, parent)
        self.guard = guard

    def acceptNavigationRequest(self, url, _kind, is_main_frame):
        return is_main_frame and url == self.guard.document


class ExactDesignView(QWebEngineView):
    """Render fixed, audited files. No user page code or external requests."""

    verified_load = Signal(bool)

    def __init__(self, parent=None, *, directory=None):
        super().__init__(parent)
        self.base = Path(directory or (ASSETS / "exact_design")).resolve()
        self.hashes = json.loads((self.base / "manifest.json").read_text(encoding="utf-8"))
        self.loaded_key: str | None = None
        self.current_key: str | None = None
        self._profile = QWebEngineProfile(self)
        if not self._profile.isOffTheRecord():
            raise RuntimeError("Exact design must use an isolated browser profile.")
        self._guard = _BlockUnapproved(self._profile)
        self._profile.setUrlRequestInterceptor(self._guard)
        self._profile.downloadRequested.connect(lambda request: request.cancel())
        page = _SealedPage(self._profile, self._guard, self)
        self.setPage(page)
        page.permissionRequested.connect(lambda permission: permission.deny())
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        for attribute in (
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
            QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard,
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
            QWebEngineSettings.WebAttribute.LocalStorageEnabled,
            QWebEngineSettings.WebAttribute.PluginsEnabled,
        ):
            page.settings().setAttribute(attribute, False)
        self.loadFinished.connect(self._loaded)

    def _loaded(self, ok: bool) -> None:
        ok = ok and self.url() == self._guard.document
        self.loaded_key = self.current_key if ok else None
        self.verified_load.emit(ok)

    def show_board(self, key: str) -> None:
        if key not in _DOCS or key not in self.hashes:
            raise ValueError("Unknown design board.")
        path = (self.base / (key + ".html")).resolve()
        if path.parent != self.base or hashlib.sha256(path.read_bytes()).hexdigest() != self.hashes[key]:
            raise ValueError("The board no longer matches the audited export.")
        self.current_key = key
        self.page().setBackgroundColor(QColor("#121512" if key.endswith("-dark") else "#F4F6F2"))
        self._guard.document = QUrl.fromLocalFile(str(path))
        self.load(self._guard.document)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.current_key != "logo":
            self.setZoomFactor(max(0.84, min(self.width() / 1440, self.height() / 900, 1.5)))


def smoke_exact_design() -> bool:
    """Frozen smoke: actual audited pages and isolated Qt channel resource."""
    view = ExactDesignView()
    channel = QWebChannel(view.page())
    view.page().setWebChannel(channel, 1)
    view.resize(1440, 900)
    view.show()
    channel_resource = QFile(":/qtwebchannel/qwebchannel.js")
    try:
        if not channel_resource.exists():
            return False
        for name in ("home-light", "home-dark", "chat-light"):
            loaded: list[bool] = []
            loop = QEventLoop()

            def received(ok, target=loaded, waiting=loop):
                target.append(ok)
                waiting.quit()

            view.verified_load.connect(received)
            view.show_board(name)
            QTimer.singleShot(8000, loop.quit)
            loop.exec()
            view.verified_load.disconnect(received)
            if loaded != [True]:
                return False
        return True
    finally:
        view.close()
        view.deleteLater()
