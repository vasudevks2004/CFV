"""Lazy, offline WebEngine renderer. The renderer has no Python tool bridge."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError
from PySide6.QtCore import QUrl, Signal
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from local_foundry.diagnostics import log_unexpected
from local_foundry.theme import ASSETS, TOKENS, accent_colors
from local_foundry.tools import object_schema

VISUAL_SCHEMA = object_schema(
    {
        "kind": {"enum": ["mermaid", "chart", "math"]},
        "source": {"type": "string", "maxLength": 50000},
        "explanation": {"type": "string", "maxLength": 10000},
    },
    ["kind", "source", "explanation"],
)
CHART_SCHEMA = object_schema(
    {
        "type": {"enum": ["bar", "line", "pie", "doughnut"]},
        "labels": {"type": "array", "maxItems": 100, "items": {"type": "string", "maxLength": 100}},
        "datasets": {
            "type": "array",
            "minItems": 1,
            "maxItems": 5,
            "items": object_schema(
                {
                    "label": {"type": "string", "maxLength": 100},
                    "data": {"type": "array", "maxItems": 100, "items": {"type": "number"}},
                },
                ["label", "data"],
            ),
        },
    },
    ["type", "labels", "datasets"],
)


class OfflineInterceptor(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl()
        allowed = False
        if url.scheme() == "file":
            target = Path(url.toLocalFile()).resolve()
            allowed = target.is_relative_to(ASSETS.resolve())
        elif url.scheme() in {"data", "about", "blob"}:
            allowed = True
        info.block(not allowed)


class RenderPage(QWebEnginePage):
    outcome = Signal(bool, str)

    def javaScriptConsoleMessage(
        self, level: QWebEnginePage.JavaScriptConsoleMessageLevel, message: str, line: int, source: str
    ) -> None:
        if message.startswith("FOUNDRY_RENDER:"):
            result = json.loads(message.removeprefix("FOUNDRY_RENDER:"))
            self.outcome.emit(result["ok"], result.get("error", ""))


class DiagramPanel(QWidget):
    outcome = Signal(bool, str)
    repair_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.ready = False
        self.pending: dict | None = None
        self.layout_box = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItems(["mermaid", "chart", "math"])
        top.addWidget(self.kind)
        render = QPushButton("Render locally")
        render.clicked.connect(self.render_editor)
        top.addWidget(render)
        for label, callback in [("Save PNG", self.save_png), ("Save SVG", self.save_svg)]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            top.addWidget(button)
        self.layout_box.addLayout(top)
        self.editor = QPlainTextEdit(
            "flowchart LR\n  You --> Python[Validated Python tools]\n  Python --> Result[Real result]"
        )
        self.editor.setMaximumHeight(140)
        self.layout_box.addWidget(self.editor)
        self.status = QLabel("Local renderer · no network access")
        self.layout_box.addWidget(self.status)
        self.profile = QWebEngineProfile(self)
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        self.interceptor = OfflineInterceptor(self.profile)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.view = QWebEngineView()
        self.page = RenderPage(self.profile, self.view)
        self.view.setPage(self.page)
        self.page.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.layout_box.addWidget(self.view)
        self.page.outcome.connect(self.completed)
        self.view.loadFinished.connect(self.loaded)
        self.view.load(QUrl.fromLocalFile(str(ASSETS / "renderer.html")))

    def loaded(self, ok: bool) -> None:
        self.ready = ok
        self.apply_theme()
        if ok and self.pending:
            self.render_spec(self.pending)
        elif not ok:
            self.completed(False, "Could not load bundled renderer")

    def apply_theme(self) -> None:
        if not self.ready:
            return
        # Send only normalized color tokens, independently from diagram data.
        mode = self.window().property("themeMode") or "dark"
        colors = TOKENS[mode]
        values = {key: colors[key] for key in ("bg", "text", "muted", "border")}
        values.update(accent_colors(mode, self.window().property("themeAccent")))
        self.page.runJavaScript("window.setFoundryPalette(" + json.dumps(values) + ")")

    def render_editor(self) -> None:
        self.render_spec(
            {"kind": self.kind.currentText(), "source": self.editor.toPlainText(), "explanation": ""}
        )

    def render_spec(self, spec: dict) -> None:
        self.pending = spec
        try:
            Draft202012Validator(VISUAL_SCHEMA).validate(spec)
            if spec["kind"] == "chart":
                chart = json.loads(spec["source"])
                Draft202012Validator(CHART_SCHEMA).validate(chart)
                if any(len(dataset["data"]) != len(chart["labels"]) for dataset in chart["datasets"]):
                    raise ValueError("Chart label/data lengths differ")
            if not self.ready:
                return
            self.kind.setCurrentText(spec["kind"])
            self.editor.setPlainText(spec["source"])
            self.page.runJavaScript("window.renderFoundry(" + json.dumps(spec) + ")")
        except (ValidationError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            log_unexpected("diagram.render", exc)
            self.completed(False, str(exc)[:2000])

    def completed(self, ok: bool, error: str) -> None:
        self.status.setText("Rendered offline" if ok else f"Render failed: {error[:300]}")
        self.outcome.emit(ok, error)

    def save_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save explanation", "explanation.png", "PNG (*.png)")
        if path:
            self.view.grab().save(path)

    def save_svg(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save explanation", "explanation.svg", "SVG (*.svg)")
        if path:

            def save(value: object) -> None:
                if value:
                    Path(path).write_text(str(value), encoding="utf-8")
                else:
                    # Raster content in a valid SVG container for math/chart renderers.
                    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

                    array = QByteArray()
                    buffer = QBuffer(array)
                    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                    pixmap = self.view.grab()
                    pixmap.save(buffer, "PNG")
                    import base64

                    png = base64.b64encode(array.data()).decode()
                    Path(path).write_text(
                        f'<svg xmlns="http://www.w3.org/2000/svg" width="{pixmap.width()}" '
                        f'height="{pixmap.height()}"><image width="100%" height="100%" '
                        f'href="data:image/png;base64,{png}"/></svg>',
                        encoding="utf-8",
                    )

            self.page.runJavaScript("document.querySelector('#drawing svg')?.outerHTML || ''", save)
