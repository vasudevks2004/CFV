from __future__ import annotations

import sqlite3
import time
from copy import deepcopy
from typing import TYPE_CHECKING

from local_foundry.diagnostics import log_unexpected
from local_foundry.events import Cancelled, Task
from local_foundry.feature_readiness import InfrastructureError
from local_foundry.sites import SiteBuilder

if TYPE_CHECKING:
    from local_foundry.site_jobs import SiteJobs

from local_foundry.site_job_contracts import _failure_message


def _build(self: SiteJobs, identifier: str, prompt: str, task: Task) -> tuple[str, str, str | None]:
    if self._builder is not None:
        self._builder.close_preview()
    self._builder = SiteBuilder(self.config, self.api, self.library)
    job = self._get_record(identifier)
    request = job.get("_request", {})
    if request.get("operation") == "checks":
        result = self._builder.retry_checks(job["site_id"], request["attempt_id"], task)
    else:
        result = self._builder.run(job["site_id"], prompt, task)
    # A checked version already promoted to immutable storage wins a
    # late Stop request. The builder checks cancellation before saving.
    state = "finished" if result.get("passed") else "failed"
    error = (
        ""
        if state == "finished"
        else "The site did not pass all checks. Your previous version and new draft were kept."
    )
    version_id = result.get("version_id")
    return state, error, version_id


def _execute(self: SiteJobs, identifier: str, prompt: str, task: Task) -> None:
    try:
        state, error, version_id = _build(self, identifier, prompt, task)
    except (Cancelled, RuntimeError, ValueError, OSError, sqlite3.Error) as exc:
        log_unexpected("sites.worker", exc)
        state = "stopped" if isinstance(exc, Cancelled) or task.cancel.event.is_set() else "failed"
        error = (
            "Stopped. Saved versions and retained draft files are available."
            if state == "stopped"
            else _failure_message(exc)
        )
        version_id = None
        with self.lock:
            job = self._get_record(identifier)
            job["_diagnostic"] = (
                exc.private_message() if isinstance(exc, InfrastructureError) else str(exc)[:6000]
            )
            job["_failure_code"] = (
                exc.code
                if isinstance(exc, InfrastructureError)
                else "storage"
                if isinstance(exc, OSError)
                else ""
            )
            self._save(job)
    with self.lock:
        job = self._get_record(identifier)
        job.update(
            state=state,
            error=error,
            version_id=version_id,
            updated_at=time.time(),
            message="Site version saved and checked." if state == "finished" else error,
        )
        self._save(job)
    self.changed()


def _run(self: SiteJobs, identifier: str, prompt: str, task: Task) -> None:
    try:
        _execute(self, identifier, prompt, task)
    except Exception as exc:
        log_unexpected("sites.worker", exc)
        with self.lock:
            job = (
                deepcopy(self._active_record)
                if identifier == self._active_id and self._active_record is not None
                else self._get_record(identifier)
            )
            job.update(
                state="failed",
                error=_failure_message(exc),
                message=_failure_message(exc),
                version_id=None,
                updated_at=time.time(),
                _diagnostic=type(exc).__name__,
                _failure_code="",
            )
            self._save(job)
        self.changed()
