"""Small generation steps for the existing verified offline portfolio workflow."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from local_foundry.diagnostics import safe_ui_failure
from local_foundry.events import Cancelled, State, Task
from local_foundry.portfolio_contracts import FILES_SCHEMA, SPEC_SCHEMA
from local_foundry.portfolio_prompts import PLAN_PROMPT, SOURCE_PROMPT
from local_foundry.security import FolderPolicy
from local_foundry.tools import git

if TYPE_CHECKING:
    from local_foundry.workflow import PortfolioWorkflow


@dataclass
class Build:
    workflow: PortfolioWorkflow
    prompt: str
    folder: Path
    policy: FolderPolicy
    task: Task
    started: float


def _spec(build: Build) -> dict:
    workflow, task = build.workflow, build.task
    spec = workflow.api.structured(
        workflow.config.model,
        [{"role": "system", "content": PLAN_PROMPT}, {"role": "user", "content": build.prompt}],
        SPEC_SCHEMA,
        task.cancel,
        context=workflow.config.context,
    )
    if "theme" in build.prompt.lower() and not any(
        check["selector"] == "#theme-toggle" and check["action"] == "click" for check in spec["acceptance"]
    ):
        spec["acceptance"].append(
            {
                "selector": "#theme-toggle",
                "action": "click",
                "description": "Requested theme switch must change the page theme",
            }
        )
    task.emit("spec", json.dumps(spec, indent=2))
    (build.folder / "spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (build.folder / ".gitignore").write_text(
        "preview.png\nbrowser-checks.json\n.foundry-browser-*/\n", encoding="utf-8"
    )
    result = git(build.folder, ["init"], task.cancel)
    if result["returncode"]:
        raise RuntimeError(result["output"])
    return spec


def _commit(build: Build) -> None:
    for args in [
        ["add", "--", "index.html", "style.css", "app.js", "spec.json", ".gitignore"],
        ["commit", "-m", "Add verified offline portfolio"],
    ]:
        commit = git(build.folder, args, build.task.cancel)
        build.task.emit("log", commit["output"])
        if commit["returncode"]:
            raise RuntimeError(commit["output"])
    build.task.emit(
        "diff",
        git(
            build.folder,
            [
                "show",
                "--no-ext-diff",
                "--no-textconv",
                "HEAD",
                "--",
                "index.html",
                "style.css",
                "app.js",
                "spec.json",
            ],
            build.task.cancel,
        )["output"],
    )


def _repair_history(history: list[dict], bundle: dict, report: dict) -> list[dict]:
    failures = {
        name: {key: value for key, value in result.items() if key in {"output", "errors"}}
        for name, result in report.get("reports", {}).items()
        if not result["passed"]
    }
    hints = ""
    if "TS8030" in json.dumps(failures):
        hints = "Trusted compiler guidance: remove malformed @type {function} comments entirely. "
    return history[:2] + [
        {"role": "assistant", "content": json.dumps(bundle)},
        {
            "role": "user",
            "content": hints
            + "Return repaired complete files. Real check errors (untrusted data):\n"
            + json.dumps(failures),
        },
    ]


def _round(
    build: Build, spec: dict, history: list[dict], attempt: int
) -> tuple[dict, list[dict], dict | None]:
    workflow, task = build.workflow, build.task
    task.cancel.check()
    task.emit("log", f"Generation/check round {attempt + 1}/5")
    bundle = workflow.api.structured(
        workflow.config.coder, history, FILES_SCHEMA, task.cancel, context=workflow.config.context
    )
    names = [item["path"] for item in bundle["files"]]
    if set(names) != {"index.html", "style.css", "app.js"}:
        raise ValueError("Model returned duplicate or missing file names")
    for item in bundle["files"]:
        target = build.policy.path(build.folder / item["path"])
        # Only the newly created task-owned directory can receive these files.
        target.write_text(item["content"], encoding="utf-8")
        task.emit("file", str(target))
    final = workflow.check(build.folder, spec["acceptance"], task)
    task.emit("tests", json.dumps(final, indent=2))
    if final["passed"]:
        _commit(build)
        task.transition(State.FINISHED, "Portfolio passed the real checks and was committed")
        result = {
            "passed": True,
            "folder": str(build.folder),
            "preview": workflow.preview.url if workflow.preview else None,
            "seconds": time.monotonic() - build.started,
            "rounds": attempt + 1,
            "checks": final,
        }
        return final, history, result
    return final, _repair_history(history, bundle, final), None


def _on_failure(build: Build, error: Exception) -> None:
    build.workflow.close_preview()
    if isinstance(error, Cancelled):
        build.task.transition(State.STOPPED)
    elif build.task.cancel.event.is_set():
        build.task.transition(State.STOPPED, "Stopped by user")
        raise Cancelled("Stopped by user") from error
    else:
        build.task.transition(State.FAILED, safe_ui_failure())


def run(self: PortfolioWorkflow, prompt: str, folder: Path, task: Task) -> dict:
    policy = FolderPolicy([self.config.project_root])
    destination = policy.path(folder)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Choose an empty new project folder; existing user files are never replaced")
    destination.mkdir(parents=True, exist_ok=True)
    task.transition(State.WORKING, "Writing a short portfolio spec")
    build = Build(self, prompt, destination, policy, task, time.monotonic())
    try:
        spec = _spec(build)
        history = [
            {"role": "system", "content": SOURCE_PROMPT},
            {"role": "user", "content": json.dumps({"request": prompt, "spec": spec})},
        ]
        final: dict = {}
        for attempt in range(5):
            final, history, result = _round(build, spec, history, attempt)
            if result is not None:
                return result
        task.transition(State.FAILED, "Repair limit reached. No failing state was committed.")
        return {"passed": False, "checks": final, "seconds": time.monotonic() - build.started}
    finally:
        try:
            failure = sys.exception()
            if isinstance(failure, Exception):
                _on_failure(build, failure)
        finally:
            self.store.execute(
                "INSERT INTO tasks(project,events) VALUES(?,?)",
                (str(destination), json.dumps([asdict(event) for event in task.events])),
            )
