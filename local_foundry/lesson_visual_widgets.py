"""Native, responsive lesson diagrams. Labels are text, never executable markup."""

import re

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QFont, QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget


def _label(text: str, *, muted: bool = False, bold: bool = False) -> QLabel:
    # QLabel's word wrap leaves a long identifier on one clipped line. Soft
    # break opportunities preserve its appearance while keeping narrow cards readable.
    displayed = re.sub(
        r"\S{25,}",
        lambda match: "\u200b".join(match[0][index : index + 20] for index in range(0, len(match[0]), 20)),
        text,
    )
    label = QLabel(displayed)
    label.setAccessibleName(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
    if muted:
        label.setObjectName("muted")
    if bold:
        font = QFont(label.font())
        font.setBold(True)
        label.setFont(font)
    return label


def _text_height(label: QLabel, width: int) -> int:
    # Measure text without the label's previous minimum height, so a diagram
    # can shrink again after switching from its narrow vertical presentation.
    metrics = label.fontMetrics()
    return max(
        metrics.height(),
        metrics.boundingRect(
            QRect(0, 0, max(1, width), 100000), Qt.TextFlag.TextWordWrap, label.text()
        ).height(),
    )


class _StepStrip(QWidget):
    """Switch the complete flow to a vertical path before nodes become cramped."""

    def __init__(self, steps: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("lessonFlowSteps")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(0)
        self.nodes: list[QFrame] = []
        self.labels: list[QLabel] = []
        self.arrows: list[QLabel] = []
        self.compact: bool | None = None
        for index, step in enumerate(steps):
            node = QFrame()
            node.setObjectName("card")
            node.setAccessibleName(f"Step {index + 1}: {step}")
            node.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            node.setMinimumHeight(64)
            content = QVBoxLayout(node)
            content.setContentsMargins(12, 10, 12, 10)
            label = _label(step)
            self.labels.append(label)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            content.addWidget(label)
            node.setProperty("lessonNode", True)
            node.setProperty("lessonEnd", index == len(steps) - 1)
            self.nodes.append(node)
            if index:
                arrow = _label("↓", muted=True)
                arrow.setAccessibleName("Then")
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                arrow.setObjectName("lessonArrow")
                self.arrows.append(arrow)
        self._reflow(True)

    def _reflow(self, compact: bool) -> None:
        if compact == self.compact:
            return
        self.compact = compact
        self.setProperty("compact", compact)
        while self.grid.count():
            self.grid.takeAt(0)
        for index in range(12):
            self.grid.setColumnStretch(index, 0)
            self.grid.setRowStretch(index, 0)
            self.grid.setColumnMinimumWidth(index, 0)
            self.grid.setRowMinimumHeight(index, 0)
        for index, node in enumerate(self.nodes):
            if compact:
                self.grid.addWidget(node, index * 2, 0)
            else:
                self.grid.addWidget(node, 0, index * 2)
                self.grid.setColumnStretch(index * 2, 1)
            if index:
                arrow = self.arrows[index - 1]
                arrow.setText("↓" if compact else "→")
                arrow.setMinimumSize(0, 0)
                arrow.setMaximumSize(16777215, 16777215)
                if compact:
                    arrow.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
                    arrow.setFixedHeight(28)
                    self.grid.setRowMinimumHeight(index * 2 - 1, 28)
                    self.grid.addWidget(arrow, index * 2 - 1, 0)
                else:
                    arrow.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
                    arrow.setFixedWidth(32)
                    self.grid.setColumnMinimumWidth(index * 2 - 1, 32)
                    self.grid.addWidget(arrow, 0, index * 2 - 1)
        self.updateGeometry()

    def _sync_height(self, width: int) -> None:
        available = width if self.compact else (width - 32 * len(self.arrows)) // len(self.nodes)
        heights = [max(64, _text_height(label, available - 28) + 26) for label in self.labels]
        for node, height in zip(self.nodes, heights, strict=False):
            node.setMinimumHeight(height)
        self.setMinimumHeight(sum(heights) + 28 * len(self.arrows) if self.compact else max(heights))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit_width(event.size().width())

    def fit_width(self, width: int) -> None:
        self._reflow(width < max(500, len(self.nodes) * 130 + len(self.arrows) * 32))
        self._sync_height(width)


def _description(spec: dict) -> str:
    parts = [spec["title"]]
    for flow in spec["flows"]:
        details = [flow["title"], *flow["steps"], flow.get("note")]
        parts.append(". ".join(filter(None, details)))
    return "\n".join(parts)


class LessonVisual(QFrame):
    def __init__(self, spec: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setProperty("lessonVisual", True)
        self.setAccessibleName("Visual explanation: " + spec["title"])
        self.description = _description(spec)
        self.setAccessibleDescription(self.description)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        content = QVBoxLayout(self)
        self.layout_box = content
        content.setContentsMargins(16, 14, 16, 16)
        content.setSpacing(14)
        self.title = _label(spec["title"], bold=True)
        self.title.setStyleSheet("font-size: 17px; font-weight: 600;")
        content.addWidget(self.title)
        self.expanded = sum(len(flow["steps"]) for flow in spec["flows"]) <= 8
        self.preview = _label(" · ".join(flow["title"] for flow in spec["flows"]), muted=True)
        self.preview.setVisible(not self.expanded)
        content.addWidget(self.preview)
        self.strips: list[_StepStrip] = []
        self.panels: list[tuple[QFrame, QLabel, _StepStrip, QLabel | None]] = []
        for flow in spec["flows"]:
            panel = QFrame()
            panel.setObjectName("lessonFlowPanel")
            box = QVBoxLayout(panel)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(8)
            heading = _label(flow["title"], bold=True)
            heading.setStyleSheet("font-size: 15px; font-weight: 600;")
            box.addWidget(heading)
            strip = _StepStrip(flow["steps"])
            self.strips.append(strip)
            box.addWidget(strip)
            note = _label(flow["note"], muted=True) if flow["note"] else None
            if note is not None:
                box.addWidget(note)
            self.panels.append((panel, heading, strip, note))
            content.addWidget(panel)
            panel.setVisible(self.expanded)
        self.expand_button = QPushButton("Collapse diagram" if self.expanded else "Expand diagram")
        self.expand_button.setObjectName("ghost")
        self.expand_button.setMinimumHeight(30)
        self.expand_button.clicked.connect(self.toggle_expanded)
        content.addWidget(self.expand_button)

    def toggle_expanded(self) -> None:
        self.expanded = not self.expanded
        self.preview.setVisible(not self.expanded)
        for panel, *_ in self.panels:
            panel.setVisible(self.expanded)
        self.expand_button.setText("Collapse diagram" if self.expanded else "Expand diagram")
        self._fit_height()
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        if self.minimumHeight():
            hint.setHeight(self.minimumHeight())
            hint.setWidth(max(300, self.width()))
        return hint

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_height()

    def _fit_height(self) -> None:
        # Use the actual wrapped note/title heights. A plain QWidget sizeHint
        # otherwise counts a two-line note as one and can overlap the last node.
        margins = self.layout_box.contentsMargins()
        width = max(1, self.contentsRect().width() - margins.left() - margins.right())
        self.title.setMinimumHeight(_text_height(self.title, width))
        if not self.expanded:
            self.preview.setMinimumHeight(_text_height(self.preview, width))
            self.setMinimumHeight(
                margins.top()
                + margins.bottom()
                + self.frameWidth() * 2
                + self.title.minimumHeight()
                + self.preview.minimumHeight()
                + self.expand_button.sizeHint().height()
                + self.layout_box.spacing() * 2
            )
            return
        for panel, heading, strip, note in self.panels:
            strip.fit_width(width)
            heading.setMinimumHeight(_text_height(heading, width))
            height = heading.minimumHeight() + strip.minimumHeight() + 8
            if note is not None:
                note.setMinimumHeight(_text_height(note, width))
                height += note.minimumHeight() + 8
            panel.setMinimumHeight(height)
        self.setMinimumHeight(
            margins.top()
            + margins.bottom()
            + self.frameWidth() * 2
            + self.title.minimumHeight()
            + sum(panel.minimumHeight() for panel, *_ in self.panels)
            + self.expand_button.sizeHint().height()
            + self.layout_box.spacing() * (len(self.panels) + 1)
        )
