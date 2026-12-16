"""Dedicated, local Work task board. It never consumes the Chat composer."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QDesktopServices

from local_foundry.controllers.work import valid_progress
from local_foundry.events import State
from local_foundry.security import PolicyError
from local_foundry.ui.exact_work_results import result_action, result_state
from local_foundry.work_tasks import WorkRunner

_MAX_PROMPT = 8000
_TASK = re.compile(r"[a-f0-9]{32}\Z")
_LEGACY = re.compile(r"c[1-9][0-9]{0,15}\Z")


def quiet_busy(window) -> bool:
    """When polled, do not post a 'task is running' status-bar message."""
    worker = getattr(window, "worker", None)
    probe = getattr(getattr(window, "mobile", None), "is_busy", None)
    return bool((worker and worker.isRunning()) or (probe() if callable(probe) else window.is_busy()))


class ExactWorkBoard:
    def __init__(self, window):
        self.window = window
        self.selection = ""
        self.generation = 0
        self.cleared = ("", 0)
        self.prompt = self._setting("workboard_draft", "")
        if not isinstance(self.prompt, str):
            self.prompt = ""
        self.prompt = self.prompt[:_MAX_PROMPT]
        self.active = None
        self.progress = None
        self.preview = ""
        self.notice = ""
        self._result_view = SimpleNamespace(
            _work_result_path=None, _exact_result_cache=None, work_results=window.work_results,
            statusBar=window.statusBar,
        )
        self._tasks = []
        self._saved = {}
        self._legacy = {}
        self._task_checked = 0.0
        self._saved_draft = self.prompt

    @property
    def identity(self):
        return f"work:{self.generation}"

    def _setting(self, key, default=None):
        try:
            return self.window.store.setting(key, default)
        except (OSError, ValueError, TypeError, sqlite3.Error):
            return default

    def _load_tasks(self, *, force=False):
        now = time.monotonic()
        if not force and now - self._task_checked < 2:
            return
        self._task_checked = now
        try:
            records = self.window.store.rows(
                "SELECT key,value FROM settings WHERE key GLOB 'workboard_task:*' ORDER BY rowid DESC LIMIT 60"
            )
            older = self.window.store.rows(
                "SELECT DISTINCT c.id,c.title FROM conversations c JOIN settings s "
                "ON s.key='work_result:'||c.id OR s.key='work_steps:'||c.id ORDER BY c.id DESC LIMIT 40"
            )
        except (sqlite3.Error, OSError):
            return
        saved = {}
        for item in records:
            ident = item["key"].removeprefix("workboard_task:")
            if not _TASK.fullmatch(ident):
                continue
            try:
                item = json.loads(item["value"])
            except (ValueError, TypeError, RecursionError):
                continue
            if isinstance(item, dict) and isinstance(item.get("title"), str):
                saved[ident] = item
        self._saved = saved
        self._legacy = {f'c{row["id"]}': str(row["title"])[:160] for row in older
                        if type(row["id"]) is int and row["id"] > 0}
        self._tasks = [{"id": ident, "label": str(item["title"])[:160]} for ident, item in saved.items()]
        self._tasks.extend({"id": ident, "label": title} for ident, title in self._legacy.items())

    def enter(self):
        self._load_tasks()
        if not self.selection and not self.generation:
            self.selection = self._tasks[0]["id"] if self._tasks else ""

    def _current(self):
        if self.active and self.active.ident == self.selection:
            return self.active.record
        if self.selection in self._saved:
            return self._saved[self.selection]
        if self.selection in self._legacy and _LEGACY.fullmatch(self.selection):
            ident = self.selection[1:]
            work = self._setting("work_steps:" + ident, {})
            return {
                "title": self._legacy[self.selection],
                "state": work.get("state", "") if isinstance(work, dict) else "",
                "steps": valid_progress(work) or [],
                "result": self._setting("work_result:" + ident, ""),
            }
        return {}

    def _set_result_path(self, record):
        value = record.get("result", "")
        prior = getattr(self, "_result_reference", None)
        if prior == value and (not value or self._result_view._work_result_path):
            return
        self._result_reference = value
        self._result_view._work_result_path = None
        if isinstance(value, str) and value:
            try:
                path, _ = self.window.work_results.validate(value)
                self._result_view._work_result_path = path
            except (ValueError, OSError, PolicyError):
                pass

    def state(self):
        self._load_tasks()
        record = self._current()
        self._set_result_path(record)
        busy = quiet_busy(self.window)
        live = self.active is not None and self.active.ident == self.selection
        return {
            "editor": True, "identity": self.identity,
            "prompt": self.prompt, "cleared_prompt": self.cleared,
            "busy": busy, "can_stop": bool(self.active and busy),
            "title": record.get("title", ""), "model": record.get("model", self.window.config.model),
            "steps": valid_progress(record) or [], "state": record.get("state", ""),
            "tasks": self._tasks, "selected_task": self.selection,
            "notice": self.notice,
            "live_preview": self.preview if live else "",
            **result_state(self._result_view),
        }

    def _store(self, ident, record):
        try:
            self.window.store.set_setting("workboard_task:" + ident, record)
            self._load_tasks(force=True)
            return True
        except (OSError, sqlite3.Error):
            self.notice = "Could not save the task. Check free disk space."
            return False

    def save_draft(self):
        if self.prompt == self._saved_draft:
            return True
        try:
            self.window.store.set_setting("workboard_draft", self.prompt)
            self._saved_draft = self.prompt
            return True
        except (OSError, sqlite3.Error):
            self.notice = "Could not save your Work draft. Keep the app open."
            return False

    def action(self, action, value):
        if action in {"workspace-work-draft", "workspace-work-submit"}:
            try:
                data = json.loads(value)
            except (ValueError, RecursionError):
                return False
            if not isinstance(data, dict) or data.get("identity") != self.identity:
                return False
            prompt = data.get("prompt")
            if not isinstance(prompt, str) or len(prompt) > _MAX_PROMPT:
                return False
            self.prompt = prompt
            if not self.save_draft():
                return True
            if action == "workspace-work-submit":
                self.submit()
            return True
        if action == "workspace-new-task" and not value:
            if self.save_draft():
                self.selection = ""
                self.generation += 1
            return True
        if action == "workspace-work-select":
            self._load_tasks(force=True)
            if value in self._saved or value in self._legacy:
                self.selection = value
                return True
            return False
        if action == "workspace-work-stop" and not value:
            if self.active and self.window.worker is self.active.worker and quiet_busy(self.window):
                self.window.stop_task()
            return True
        if value or quiet_busy(self.window):
            return False
        self._set_result_path(self._current())
        if action == "workspace-result" and self._result_view._work_result_path:
            path = self.window.work_results.open_path(self._result_view._work_result_path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            return True
        return result_action(self._result_view, action)

    def submit(self):
        if quiet_busy(self.window) or self.active is not None:
            self.notice = "A task is already running. Your Work draft is saved."
            return
        text = self.prompt.strip()
        if not text:
            self.notice = "Describe the task or draft you want first."
            return
        w = self.window
        ident = uuid4().hex
        record = {"title": text.splitlines()[0][:100], "state": "working", "steps": [],
                  "model": w.config.model, "result": ""}
        if not self._store(ident, record):
            return
        relay = _WorkRelay(w, self, ident, record)
        if not w.start_job(lambda task: _run(w.api, w.config, text, task), relay=relay):
            record["state"] = "failed"
            self._store(ident, record)
            self.notice = "Couldn't start the Work task. Your draft is saved."
            relay.deleteLater()
            return
        relay.worker = w.worker
        self.notice = ""
        self.preview = ""
        self.active = relay
        self.selection = ident
        previous = self.prompt
        self.prompt = ""
        if self.save_draft():
            self.cleared = (previous, self.cleared[1] + 1)
        else:
            self.prompt = previous


def _run(api, config, prompt, task):
    task.transition(State.WORKING, "Making a work plan")
    identifier = str(uuid4())
    last = 0.0

    def update(text):
        nonlocal last
        now = time.monotonic()
        if now - last >= .2:
            task.emit("work_preview", text[:4800])
            last = now

    WorkRunner(api, config.model, config.context, config.project_root).run(
        prompt, task.cancel, identifier=identifier,
        progress=lambda steps: task.emit("work_plan", json.dumps(steps)), text=update,
    )
    return f"work/{identifier}/result.md"


class _WorkRelay(QObject):
    """Keep shared worker admission/lifecycle but never write to Chat history."""

    def __init__(self, window, board, ident, record):
        super().__init__(window)
        self.window, self.board, self.ident, self.record = window, board, ident, record
        self.worker = None

    @Slot(dict)
    def task_event(self, event):
        if event["kind"] == "work_plan":
            steps = valid_progress({"steps": json.loads(event["text"])})
            if steps is not None:
                self.record["steps"] = steps
        elif event["kind"] == "work_preview":
            self.board.preview = event["text"]

    @Slot(str, dict)
    def ask(self, _action, _payload):
        if self.worker is not None:
            self.worker.approval_ready.set()

    @Slot(object)
    def done(self, result):
        try:
            _, relative = self.window.work_results.validate(result)
        except (ValueError, OSError, TypeError, PolicyError):
            self.failed("The generated draft could not be verified.")
            return
        self.record.update(state="finished", result=relative)
        self.board._store(self.ident, self.record)

    @Slot(str)
    def failed(self, error):
        state = "stopped" if error == "Stopped by user" else "failed"
        self.record["state"] = state
        for step in self.record["steps"]:
            if step["state"] == "working":
                step["state"] = state
        self.board.notice = ("Stopped. You can start another task." if state == "stopped"
                             else "Couldn't complete this Work task. Check the local model and try again.")
        self.board._store(self.ident, self.record)

    @Slot()
    def finished(self):
        self.board.active = None
        self.board.preview = ""
        self.window.stop.hide()
        self.window.send_button.setEnabled(True)
        self.window.model.setEnabled(True)
        self.window.plugins_page.set_busy(False)
        self.window.refresh_sites()
        self.deleteLater()
