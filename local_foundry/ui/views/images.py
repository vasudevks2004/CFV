"""Focused native images widgets; actions are explicit intents."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from local_foundry.ui.views.common import button, label


class ImagesPage(QWidget):
    EXPORTED_FIELDS = ("generated_image", "image_model", "image_prompt", "image_status")
    generate_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_image_request()

    def _build_image_request(self) -> None:
        page = self
        layout = QVBoxLayout(page)
        layout.addWidget(label("Make room for an image.", "title"))
        layout.addWidget(
            label(
                (
                    "The language model unloads first. Image weights load only for "
                    "this request and release afterward."
                ),
                "muted",
            )
        )
        self.image_model = QComboBox()
        self.image_model.addItem("SD-Turbo · local fallback", "sd-turbo")
        self.image_model.addItem("FLUX.2 klein · experimental NF4", "flux-klein-4bit")
        self.image_model.addItem("Z-Image-Turbo · experimental", "z-image-turbo")
        layout.addWidget(self.image_model)
        self.image_prompt = QPlainTextEdit()
        self.image_prompt.setPlaceholderText("Describe an image…")
        self.image_prompt.setMaximumHeight(100)
        layout.addWidget(self.image_prompt)
        layout.addWidget(button("Generate offline · 512 × 512", self.generate_requested.emit, "primary"))
        self.image_status = label("Experimental profiles require separate laptop validation.", "muted")
        layout.addWidget(self.image_status)
        self.generated_image = QLabel("Initial weight downloads are separate. No runtime downloads.")
        self.generated_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.generated_image, 1)
