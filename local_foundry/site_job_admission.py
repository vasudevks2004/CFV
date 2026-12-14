"""Validate, durably admit and start an idempotent Sites request."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from copy import deepcopy
from dataclasses import dataclass
from threading import Thread
from typing import TYPE_CHECKING
from uuid import uuid4

from local_foundry.events import Task
from local_foundry.site_job_contracts import (
    FIRST_PRINTABLE_CODEPOINT,
    MAX_SITE_PROMPT_BYTES,
    MAX_SITE_PROMPT_CHARS,
    MAX_SITE_TITLE_CHARS,
    SiteJobError,
    _valid_record,
    canonical_id,
)

if TYPE_CHECKING:
    from local_foundry.site_jobs import SiteJobs


@dataclass(frozen=True)
class Request:
    request_id: str
    prompt: str
    title: str
    site_id: str | None
    digest: str


def _request(body: dict, site_id: str | None, digest_override: str | None) -> Request:
    allowed = {"title", "prompt", "request_id"} if site_id is None else {"prompt", "request_id"}
    if not isinstance(body, dict) or set(body) - allowed:
        raise SiteJobError(400, "This Sites request has unsupported fields.")
    request_id = canonical_id(body.get("request_id"))
    prompt, title = body.get("prompt"), body.get("title", "New site")
    if (
        not isinstance(prompt, str)
        or not prompt.strip()
        or len(prompt) > MAX_SITE_PROMPT_CHARS
        or "\x00" in prompt
    ):
        raise SiteJobError(400, "Describe the site or change in up to 8,000 characters.")
    if site_id is None and (
        not isinstance(title, str)
        or not title.strip()
        or len(title) > MAX_SITE_TITLE_CHARS
        or any(ord(char) < FIRST_PRINTABLE_CODEPOINT for char in title)
    ):
        raise SiteJobError(400, "Choose a site title of up to 80 characters.")
    try:
        if len(prompt.encode("utf-8")) > MAX_SITE_PROMPT_BYTES:
            raise UnicodeError()
        title.encode("utf-8")
    except UnicodeError:
        raise SiteJobError(400, "Use valid text within the website request size limit.") from None
    if site_id is not None:
        site_id = canonical_id(site_id)
    digest = (
        digest_override
        or hashlib.sha256(json.dumps([site_id, title, prompt], ensure_ascii=False).encode()).hexdigest()
    )
    return Request(request_id, prompt, title, site_id, digest)


def _previous(self: SiteJobs, request: Request) -> dict | None:
    previous = self.store.setting("sites_request:" + request.request_id)
    if not isinstance(previous, dict):
        return None
    if previous.get("digest") != request.digest:
        raise SiteJobError(409, "This request identifier was already used for a different Sites request.")
    try:
        return self.get_job(previous["job_id"])
    except SiteJobError:
        raise SiteJobError(
            410, "This old request was already accepted. Open its saved site instead of resending it."
        ) from None


def _new_record(self: SiteJobs, request: Request, operation: str, attempt_id: str | None) -> dict:
    previous_version = (
        self.library.get_site(request.site_id)["current_version_id"] if request.site_id else None
    )
    now = time.time()
    job: dict = {
        "id": str(uuid4()),
        "site_id": request.site_id or request.request_id,
        "kind": "revise" if request.site_id else "create",
        "state": "working",
        "message": "Preparing the site build",
        "error": "",
        "version_id": None,
        "events": [],
        "created_at": now,
        "updated_at": now,
        "_request": {
            "title": request.title.strip(),
            "prompt": request.prompt.strip(),
            "request_id": request.request_id,
            "previous_version_id": previous_version,
        },
    }
    if operation == "checks":
        job["_request"].update(operation="checks", attempt_id=attempt_id)
        job["message"] = "Preparing checks for retained website files"
    return job


def _save_receipt(self: SiteJobs, request: Request, job: dict) -> None:
    with self.store.lock, self.store.db:
        for key, value in [
            ("sites_job:" + job["id"], job),
            ("sites_request:" + request.request_id, {"digest": request.digest, "job_id": job["id"]}),
        ]:
            self.store.db.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value))
            )


def _start(self: SiteJobs, request: Request, job: dict) -> None:
    started = False
    try:
        if request.site_id is None:
            self.library.create_site(
                request.title.strip(), request.prompt.strip(), site_id=request.request_id
            )
        task = Task(lambda event: self._event(job["id"], event))
        self._task, self._active_id = task, job["id"]
        self._active_record = deepcopy(job)
        self._thread = Thread(
            target=self._run,
            args=(job["id"], request.prompt.strip(), task),
            name="naadan-sites-build",
            daemon=True,
        )
        self._thread.start()
        started = True
    finally:
        if not started and isinstance(sys.exception(), Exception):
            job.update(
                state="failed",
                message="The site build could not start.",
                error="The site build could not start. Check saved storage and try a new request.",
                updated_at=time.time(),
            )
            self._save(job)
            self.changed()


def _prune(self: SiteJobs, job: dict) -> None:
    # Full reports are bounded; request receipts remain as tombstones.
    records = []
    for row in self.store.rows("SELECT key,value FROM settings WHERE key LIKE 'sites_job:%'"):
        try:
            value = json.loads(row["value"])
            if _valid_record(value) and value["id"] != job["id"]:
                records.append((value["created_at"], row["key"]))
            elif not _valid_record(value):
                records.append((-1, row["key"]))
        except (ValueError, TypeError, AttributeError, RecursionError):
            records.append((-1, row["key"]))
    for _, key in sorted(records, reverse=True)[63:]:
        self.store.execute("DELETE FROM settings WHERE key=?", (key,))


def _submit(
    self: SiteJobs,
    body: dict,
    *,
    site_id: str | None = None,
    operation: str = "build",
    attempt_id: str | None = None,
    digest_override: str | None = None,
) -> dict:
    request = _request(body, site_id, digest_override)
    with self.lock:
        previous = _previous(self, request)
        if previous is not None:
            return previous
        if self.is_busy() or self.other_busy():
            raise SiteJobError(409, "Finish or stop the current laptop task before building a site.")
        job = _new_record(self, request, operation, attempt_id)
        _save_receipt(self, request, job)
        _start(self, request, job)
        _prune(self, job)
    self.changed()
    return self.get_job(job["id"])
