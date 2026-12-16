"""Exact local Windows actions with native one-use approvals."""

import json
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from local_foundry import stark_portfolio, stark_workflows
from local_foundry.security import Approvals, PolicyError
from local_foundry.stark_automation import StarkAutomation, approval_details
from local_foundry.stark_windows import interactive_stark, launch_verified
from local_foundry.ui.adapters import stark_editor

_APPROVAL_SECONDS = 120
_MAX_ACTION_LENGTH = 512
_commands = {
    "open calculator": "calculator",
    "open notepad": "notepad",
    "open notpad": "notepad",
}


def parse_exact(text: str) -> tuple[str, str] | None:
    """Pure allowlist; never resolve paths, open dialogs or call a model."""
    if not isinstance(text, str) or len(text) > _MAX_ACTION_LENGTH:
        return None
    normalized = text.strip().casefold()
    if normalized == "open google":
        return "google", ""
    if stark_editor.wants_editor(normalized):
        return "editor", ""
    if stark_portfolio.requested(normalized):
        return "portfolio", ""
    if slug := stark_workflows.project_slug(normalized):
        return "project", slug
    app = _commands.get(normalized)
    return ("app", app) if app is not None else None


def recognizes(text: str) -> bool:
    return parse_exact(text) is not None


def handle_exact(parent: QWidget, text: str, profile: Path) -> str | None:
    intent = parse_exact(text)
    if intent is None:
        return None
    if not interactive_stark():
        return "This action requires an unlocked local desktop on STARK. Nothing was opened or created."
    action, target = intent
    if action == "google":
        return _google(parent, profile)
    if action == "editor":
        return stark_editor.pick_and_offer(parent)
    if action == "portfolio":
        return _portfolio(parent, profile)
    if action == "project":
        return _project(parent, profile, target)
    app = target
    payload = approval_details(app)
    label = payload["label"]
    dialog = QMessageBox(parent)
    dialog.setWindowTitle("STARK action approval")
    dialog.setText(f"Open {label} on STARK?")
    dialog.setInformativeText("This approval is for one launch only.")
    dialog.setStandardButtons(QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
    offered = time.monotonic()
    if dialog.exec() != QMessageBox.StandardButton.Open:
        return "Cancelled. No app opened."
    if time.monotonic() - offered > _APPROVAL_SECONDS:
        return "Approval expired. Submit the request again."

    def audit(action, target, outcome):
        item = {"at": datetime.now(UTC).isoformat(), "action": action, "target": target, "outcome": outcome}
        with (profile / "stark-activity.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item) + "\n")

    approvals = Approvals()
    automation = StarkAutomation(
        approvals, interactive_stark=interactive_stark, launch_app=launch_verified, audit=audit
    )
    try:
        automation.open_app(app, approvals.issue("stark.open_app", payload))
    except PolicyError as error:
        return str(error)
    except OSError:
        return "Could not record the action. Check the app before retrying."
    return f"{label} opened on STARK. The app window was verified."


def _confirm(
    parent: QWidget, title: str, details: str, *, create: bool = False, contents: str = ""
) -> str | None:
    dialog = QMessageBox(parent)
    dialog.setWindowTitle("STARK action approval")
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(title)
    dialog.setInformativeText(details)
    if contents:
        dialog.setDetailedText(contents)
    button = "Create project" if create else "Open Google"
    action = dialog.addButton(button, QMessageBox.ButtonRole.AcceptRole)
    cancel = dialog.addButton(QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(cancel)
    offered = time.monotonic()
    dialog.exec()
    if dialog.clickedButton() is not action:
        return "Cancelled. Nothing changed."
    if time.monotonic() - offered > _APPROVAL_SECONDS:
        return "Approval expired. Submit the request again."
    return None


def _record(profile: Path, action: str, outcome: str) -> None:
    item = {"at": datetime.now(UTC).isoformat(), "device": "STARK", "action": action, "outcome": outcome}
    with (profile / "stark-activity.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item) + "\n")


def _google(parent: QWidget, profile: Path) -> str:
    details = stark_workflows.google_details()
    refusal = _confirm(
        parent, "Open Google on STARK?", "Open https://www.google.com/ in your default browser."
    )
    if refusal:
        return refusal
    action = "stark.open_google"
    approvals = Approvals()
    try:
        _record(profile, action, "approved")
        stark_workflows.open_google(approvals, approvals.issue(action, details))
    except (OSError, PolicyError):
        return "Google launch could not be dispatched."
    with suppress(OSError):
        _record(profile, action, "dispatched")
    return "Sent Google to your default browser. I haven’t verified that the page loaded."


def _project(parent: QWidget, profile: Path, slug: str) -> str:
    selected = QFileDialog.getExistingDirectory(
        parent, "Choose a parent folder for your Hello World project"
    )
    if not selected:
        return "Cancelled. No project created."
    folder = Path(selected)
    try:
        target = stark_workflows.project_target(folder, slug)
    except (OSError, PolicyError) as error:
        return str(error)
    details = stark_workflows.project_details(target)
    reflection = f"Create the folder and one new file, without overwriting anything:\n{details['file']}"
    if refusal := _confirm(parent, "Create a Hello World project on STARK?", reflection, create=True):
        return refusal
    action = "stark.create_project"
    approvals = Approvals()
    try:
        _record(profile, action, "approved")
        grant = approvals.issue(action, details)
        output = stark_workflows.create_project(approvals, grant, folder, slug, details)
    except PolicyError as error:
        return str(error)
    except OSError:
        return "I couldn’t finish creating the project. The folder may exist; check it before retrying."
    with suppress(OSError):
        _record(profile, action, "created")
    editor = stark_editor.offer(parent, output.parent)
    return f"Created `{output}`. {editor}"


def _portfolio(parent: QWidget, profile: Path) -> str:
    selected = QFileDialog.getExistingDirectory(parent, "Choose where to create your portfolio")
    if not selected:
        return "Cancelled. No portfolio created."
    directory = Path(selected)
    try:
        target = stark_portfolio.target_folder(directory)
    except (OSError, PolicyError) as error:
        return str(error)
    plan = stark_portfolio.plan(target)
    paths = "\n".join(item["path"] for item in plan["files"])
    summary = f"Create a new folder and two files locally, without overwriting or publishing:\n{paths}"
    if refusal := _confirm(
        parent, "Create your portfolio on STARK?", summary, create=True,
        contents=stark_portfolio.content_preview(),
    ):
        return refusal
    approvals = Approvals()
    action = stark_portfolio.ACTION
    try:
        _record(profile, action, "approved")
        created = stark_portfolio.create(approvals, approvals.issue(action, plan), directory, plan)
    except PolicyError as error:
        return str(error)
    except OSError:
        return "The portfolio did not finish. Check the approved folder for partial files before retrying."
    with suppress(OSError):
        _record(profile, action, "created")
    editor = stark_editor.offer(parent, created)
    return (
        f"Created and checked your local portfolio at `{created}`. "
        "Open `index.html` to see it. Nothing was published. " + editor
    )
