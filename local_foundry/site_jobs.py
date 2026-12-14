from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from copy import deepcopy
from datetime import datetime
from threading import RLock, Thread, current_thread
from typing import cast
from uuid import uuid4

from local_foundry import site_job_admission, site_job_events, site_job_worker
from local_foundry.cancellation_worker import start as cancel_async
from local_foundry.config import Config
from local_foundry.diagnostics import log_expected
from local_foundry.events import Task
from local_foundry.ollama import Ollama
from local_foundry.site_job_contracts import _PUBLIC_FIELDS as _PUBLIC_FIELDS  # noqa: PLC0414
from local_foundry.site_job_contracts import _STORAGE_WARNING as _STORAGE_WARNING  # noqa: PLC0414
from local_foundry.site_job_contracts import FIRST_PRINTABLE_CODEPOINT as FIRST_PRINTABLE_CODEPOINT  # noqa: PLC0414
from local_foundry.site_job_contracts import MAX_SITE_PROMPT_BYTES as MAX_SITE_PROMPT_BYTES  # noqa: PLC0414
from local_foundry.site_job_contracts import MAX_SITE_PROMPT_CHARS as MAX_SITE_PROMPT_CHARS  # noqa: PLC0414
from local_foundry.site_job_contracts import MAX_SITE_TITLE_CHARS as MAX_SITE_TITLE_CHARS  # noqa: PLC0414
from local_foundry.site_job_contracts import MAX_TIMESTAMP_SECONDS as MAX_TIMESTAMP_SECONDS  # noqa: PLC0414
from local_foundry.site_job_contracts import UUID_TEXT_LENGTH as UUID_TEXT_LENGTH  # noqa: PLC0414
from local_foundry.site_job_contracts import SiteJobError as SiteJobError  # noqa: PLC0414
from local_foundry.site_job_contracts import _failure_message as _failure_message  # noqa: PLC0414
from local_foundry.site_job_contracts import _timestamp as _timestamp  # noqa: PLC0414
from local_foundry.site_job_contracts import _valid_record as _valid_record  # noqa: PLC0414
from local_foundry.site_job_contracts import canonical_id as canonical_id  # noqa: PLC0414
from local_foundry.sites import SiteBuilder, SiteLibrary
from local_foundry.storage import Store


class SiteJobs:
    def __init__(
        self,
        config: Config,
        api: Ollama,
        store: Store,
        lock: RLock,
        *,
        other_busy: Callable[[], bool],
        changed: Callable[[], None],
        notify: Callable[[str], None] | None = None,
    ):
        self.config, self.api, self.store = config, api, store
        self.library = SiteLibrary(config.project_root)
        self.lock, self.other_busy, self.changed = lock, other_busy, changed
        self.notify = notify or (lambda message: None)
        self._thread: Thread | None = None
        self._task: Task | None = None
        self._active_id: str | None = None
        self._active_record: dict | None = None
        self._builder: SiteBuilder | None = None
        self._pending: dict[str, dict] = {}
        for row in store.rows("SELECT key,value FROM settings WHERE key LIKE 'sites_job:%'"):
            try:
                job = json.loads(row["value"])
                if _valid_record(job) and job["state"] == "working":
                    self._recover(job)
                    self._save(job)
            except (ValueError, TypeError, AttributeError, RecursionError) as exc:
                log_expected("sites.invalid_job_record", exc)
                continue

    def is_busy(self) -> bool:
        with self.lock:
            self._flush_pending()
            return bool(self._pending or (self._thread and self._thread.is_alive()))

    def _save(self, job: dict) -> bool:
        # Update the read path before attempting disk I/O. A failed checkpoint
        # must not discard the terminal state or allow another task to start.
        self._pending[job["id"]] = deepcopy(job)
        if job["id"] == self._active_id:
            self._active_record = deepcopy(job)
        try:
            self.store.set_setting("sites_job:" + job["id"], job)
        except (sqlite3.Error, OSError, ValueError, TypeError):
            return False
        self._pending.pop(job["id"], None)
        return True

    def _flush_pending(self) -> None:
        for job in list(self._pending.values()):
            self._save(job)

    def _get_record(self, identifier: str) -> dict:
        job = self._pending.get(identifier)
        if (
            job is None
            and identifier == self._active_id
            and self._active_record is not None
            and self._thread is not None
            and self._thread.is_alive()
        ):
            job = self._active_record
        if job is None:
            try:
                job = self.store.setting("sites_job:" + identifier)
            except (ValueError, TypeError, RecursionError):
                job = None
        if not isinstance(job, dict) or not _valid_record(job) or job["id"] != identifier:
            raise SiteJobError(404, "This Sites job is no longer available. Open its saved project.")
        return deepcopy(job)

    def _public(self, job: dict) -> dict:
        result = deepcopy({key: value for key, value in job.items() if key in _PUBLIC_FIELDS})
        if job["id"] in self._pending:
            result.update(persistence_pending=True, storage_warning=_STORAGE_WARNING)
        return result

    def _recover(self, job: dict) -> None:
        request = job.get("_request")
        job.update(
            state="stopped",
            message="Interrupted when the laptop restarted.",
            error="The build was interrupted. Saved versions and retained drafts are available.",
            updated_at=time.time(),
        )
        if not isinstance(request, dict):
            return
        try:
            # Recreate only the deterministic empty project when the process
            # died after admission but before its filesystem journal existed.
            folder = self.library._path(self.library.root / job["site_id"])
            if not folder.exists():
                if job.get("kind") != "create":
                    return
                record = self.library.create_site(request["title"], request["prompt"], site_id=job["site_id"])
            else:
                record = self.library.get_site(job["site_id"])
            attempt = record.get("last_attempt")
            if not isinstance(attempt, dict) or attempt.get("status") != "ready":
                return
            if not record.get("current_version_id") or record["current_version_id"] == request.get(
                "previous_version_id"
            ):
                return
            # This journal contains the full request. Check the exact attempt,
            # not just the truncated prompt shown in public version history.
            attempt_id = canonical_id(attempt.get("id"))
            folder = self.library._path(self.library.root / job["site_id"] / "attempts" / attempt_id)
            journal = self.library._read_json(folder / "attempt.json")
            began = datetime.fromisoformat(journal["created_at"]).timestamp()
            if journal.get("prompt") != request["prompt"] or began + 0.01 < job["created_at"]:
                return
            job.update(
                state="finished",
                error="",
                version_id=record["current_version_id"],
                message="Site version saved and checked before the laptop restarted.",
            )
        except (OSError, ValueError, TypeError, LookupError, KeyError, RuntimeError):
            # The accepted request remains in the private durable report even
            # when storage or a corrupt project prevents journal recovery.
            return

    def get_job(self, identifier: str) -> dict:
        identifier = canonical_id(identifier)
        with self.lock:
            self._flush_pending()
            return self._public(self._get_record(identifier))

    def latest_job(self, site_id: str | None = None) -> dict | None:
        with self.lock:
            self._flush_pending()
            jobs = dict(self._pending)
            for row in self.store.rows("SELECT value FROM settings WHERE key LIKE 'sites_job:%'"):
                try:
                    job = json.loads(row["value"])
                    if _valid_record(job):
                        jobs.setdefault(job["id"], job)
                except (ValueError, TypeError, RecursionError) as exc:
                    log_expected("sites.invalid_history_record", exc)
                    continue
            selected = [job for job in jobs.values() if site_id is None or job["site_id"] == site_id]
            return self._public(max(selected, key=lambda item: item["created_at"])) if selected else None

    def submit(self, body: dict, *, site_id: str | None = None) -> dict:
        return self._submit(body, site_id=site_id)

    def recover_request(self, site_id: str) -> str:
        """Desktop-only: return full accepted text for an explicit draft action."""
        site_id = canonical_id(site_id)
        with self.lock:
            latest = self.latest_job(site_id)
            if latest is not None:
                request = self._get_record(latest["id"]).get("_request")
                if isinstance(request, dict) and isinstance(request.get("prompt"), str):
                    prompt = cast(str, request["prompt"])
                    if (
                        prompt.strip()
                        and len(prompt) <= MAX_SITE_PROMPT_CHARS
                        and len(prompt.encode("utf-8")) <= MAX_SITE_PROMPT_BYTES
                    ):
                        return prompt
            return self.library.retained_request(site_id)

    def recovery_options(self, site_id: str) -> dict:
        site_id = canonical_id(site_id)
        with self.lock:
            try:
                self.library.retained_attempt(site_id)
                can_check = True
            except (OSError, ValueError, TypeError, LookupError, KeyError, RuntimeError):
                can_check = False
            try:
                can_recover = bool(self.recover_request(site_id))
            except (OSError, ValueError, TypeError, LookupError, KeyError, RuntimeError):
                can_recover = False
            return {"can_retry_checks": can_check, "can_recover_request": can_recover}

    def retry_checks(self, site_id: str, *, request_id: str | None = None) -> dict:
        """Desktop-only idempotent admission; retained files are never regenerated."""
        site_id = canonical_id(site_id)
        request_id = canonical_id(request_id) if request_id is not None else str(uuid4())
        digest = hashlib.sha256(json.dumps(["retry_checks", site_id]).encode()).hexdigest()
        with self.lock:
            previous = self.store.setting("sites_request:" + request_id)
            if isinstance(previous, dict):
                if previous.get("digest") != digest:
                    raise SiteJobError(
                        409, "This request identifier was already used for a different Sites request."
                    )
                try:
                    return self.get_job(previous["job_id"])
                except SiteJobError:
                    raise SiteJobError(
                        410, "This old check request was already accepted. Open its saved site."
                    ) from None
            if self.is_busy() or self.other_busy():
                raise SiteJobError(
                    409, "Finish or stop the current laptop task before retrying website checks."
                )
            material = self.library.retained_attempt(site_id)
            return self._submit(
                {"request_id": request_id, "prompt": material["prompt"]},
                site_id=site_id,
                operation="checks",
                attempt_id=material["attempt_id"],
                digest_override=digest,
            )

    def _submit(
        self,
        body: dict,
        *,
        site_id: str | None = None,
        operation: str = "build",
        attempt_id: str | None = None,
        digest_override: str | None = None,
    ) -> dict:
        return site_job_admission._submit(
            self,
            body,
            site_id=site_id,
            operation=operation,
            attempt_id=attempt_id,
            digest_override=digest_override,
        )

    def _event(self, identifier: str, event: dict) -> None:
        return site_job_events._event(self, identifier, event)

    def _run(self, identifier: str, prompt: str, task: Task) -> None:
        return site_job_worker._run(self, identifier, prompt, task)

    def cancel(self, identifier: str) -> dict:
        with self.lock:
            job = self._get_record(identifier)
            if job["state"] == "working" and identifier == self._active_id and self._task is not None:
                cancel_async(self._task.cancel, self.notify, name="naadan-sites-stop")
            return self._public(job)

    def cancel_active(self) -> bool:
        with self.lock:
            if self._thread and self._thread.is_alive() and self._active_id:
                self.cancel(self._active_id)
                return True
            return False

    def close(self) -> None:
        self.cancel_active()
        worker = self._thread
        if worker is not None and worker is not current_thread():
            worker.join(timeout=20)
        if self.is_busy():
            raise RuntimeError(
                "Sites is still stopping or saving. Keep naadan.ai open until its draft and status are saved."
            )
        if self._builder is not None:
            self._builder.close_preview()
