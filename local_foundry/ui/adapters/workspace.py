"""Workspace widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap

from local_foundry.events import State, Task
from local_foundry.images import generate
from local_foundry.security import PolicyError

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def build_from_workspace(window: MainWindow) -> None:
    if window.is_busy():
        return
    prompt = window.composer.toPlainText().strip() or (
        "Build an accessible portfolio for a software engineer with projects, about and contact sections."
    )
    window.launch_portfolio(prompt)


def launch_portfolio(window: MainWindow, prompt: str) -> None:
    try:
        folder = window.policy.path(window.project.text().strip())
        if folder == window.config.project_root.resolve():
            raise ValueError("Choose a new subfolder")
        window.show_workspace()
        window.start_job(lambda task: window.workflow.run(prompt, folder, task))
    except (OSError, ValueError, RuntimeError, PolicyError) as exc:
        window.notify(str(exc))


def open_preview(window: MainWindow) -> None:

    value = window.preview_url.text()
    if window.workflow.preview and value == window.workflow.preview.url:
        QDesktopServices.openUrl(QUrl(value))


def unload(window: MainWindow) -> None:
    if window.is_busy():
        return

    def operation(task: Task) -> str:
        task.transition(State.WORKING, "Unloading language models")
        with window.api.lease(None, task.cancel):
            return "All Ollama models unloaded."

    window.start_job(operation)


def make_image(window: MainWindow) -> None:
    if window.is_busy() or not window.image_prompt.toPlainText().strip():
        return
    prompt, model = window.image_prompt.toPlainText(), window.image_model.currentData()
    output = window.config.project_root / "images" / f"image-{time.time_ns()}.png"

    def operation(task: Task) -> dict:
        task.transition(State.WORKING, "Generating image locally")
        return generate(window.api, window.policy, prompt, output, task.cancel, model)

    def finished(result: dict) -> None:
        window.display_image(result)
        window.logs.appendPlainText(json.dumps(result, indent=2))

    window.start_job(operation, finished)


def display_image(window: MainWindow, result: dict) -> None:
    window.generated_image.setPixmap(
        QPixmap(result["path"]).scaled(
            700, 600, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
    )
    peak = result.get("worker", {}).get("peak_torch_vram_mb")
    window.image_status.setText(
        f"Generated in {result['seconds']:.1f}s" + (f" · Torch peak {peak:.0f} MB" if peak else "")
    )


ACTIONS = (
    build_from_workspace,
    launch_portfolio,
    open_preview,
    unload,
    make_image,
    display_image,
)
