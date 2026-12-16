"""Confirming the editor handoff is independent of creating or modifying files."""

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from local_foundry import stark_editor
from local_foundry.security import Approvals, PolicyError

_APPROVAL_SECONDS = 120
_OPEN_EXISTING = {
    f"{opening} {editor}"
    for opening in ("open my project in", "open a project in", "open project in")
    for editor in ("antigravity", "antygravity")
}


def wants_editor(text: str) -> bool:
    return text.strip().casefold().removesuffix(".") in _OPEN_EXISTING


def pick_and_offer(parent: QWidget) -> str:
    folder = QFileDialog.getExistingDirectory(parent, "Choose a project folder to open in Antigravity IDE")
    if not folder:
        return "Cancelled. No editor was opened."
    return offer(parent, Path(folder))


def offer(parent: QWidget, folder: Path) -> str:
    try:
        details = stark_editor.approve_details(folder)
    except (OSError, PolicyError):
        return f"Open this folder manually in Antigravity IDE: {folder}"
    dialog = QMessageBox(parent)
    dialog.setWindowTitle("STARK editor approval")
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText("Open this project in Antigravity IDE?")
    dialog.setInformativeText(
        f"Folder: {details['folder']}\nApp: {details['app']}\n\n"
        "Only approve if this is the editor you installed. Naadan won't run project code or start an agent."
    )
    dialog.setStandardButtons(QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
    start = time.monotonic()
    if dialog.exec() != QMessageBox.StandardButton.Open:
        return "Editor not opened."
    if time.monotonic() - start > _APPROVAL_SECONDS:
        return "Editor approval expired. Ask to open the project again."
    approvals = Approvals()
    try:
        stark_editor.launch(approvals, approvals.issue(stark_editor.ACTION, details), folder, details)
    except PolicyError as error:
        return str(error)
    except OSError:
        return f"Windows could not launch Antigravity IDE. Open this folder manually: {folder}"
    return f"Asked Antigravity IDE to open {folder}. Check the editor for the folder."
