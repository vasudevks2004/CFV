"""Durable, idempotent Sites jobs shared by the laptop and paired phone."""

import hashlib
import json
import math
import time
from collections.abc import Callable
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from threading import RLock, Thread, current_thread
from typing import cast
from uuid import UUID, uuid4

from local_foundry.config import Config
from local_foundry.events import Cancelled, Task
from local_foundry.feature_readiness import InfrastructureError
from local_foundry.ollama import Ollama
from local_foundry.sites import SiteBuilder, SiteLibrary
from local_foundry.storage import Store

MAX_TIMESTAMP_SECONDS = 1000000000000.0
UUID_TEXT_LENGTH = 36
MAX_SITE_PROMPT_CHARS = 8000
MAX_SITE_PROMPT_BYTES = 32000
MAX_SITE_TITLE_CHARS = 80
FIRST_PRINTABLE_CODEPOINT = 32


class SiteJobError(RuntimeError):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


_PUBLIC_FIELDS = {
    "id",
    "site_id",
    "kind",
    "state",
    "message",
    "error",
    "version_id",
    "events",
    "created_at",
    "updated_at",
}
_STORAGE_WARNING = (
    "The latest Sites status has not been saved. Keep naadan.ai open and free local "
    "storage; saved website files and your request are retained. Saving will be retried."
)


def _timestamp(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 <= value < MAX_TIMESTAMP_SECONDS
        and math.isfinite(value)
    )


def _failure_message(exc: Exception) -> str:
    # Only stable messages emitted by our prerequisite boundary may cross into
    # the public job. Model/server exceptions can contain private endpoint data.
    message = str(exc)
    if isinstance(exc, InfrastructureError):
        return exc.user_message
    if isinstance(exc, OSError):
        return str(InfrastructureError("storage"))
    if isinstance(exc, RuntimeError):
        if message.startswith("Website checks need Node.js."):
            return (
                "Website checks need Node.js. Install the optional website tools, then retry this saved site."
            )
        if message.startswith("Website validation tools are unavailable."):
            return (
                "Website validation tools are unavailable. Choose the tools "
                "folder in Advanced settings, then retry this saved site."
            )
        if message.startswith("Website checks need the optional local browser/Python"):
            return (
                "Website checks need the optional local browser/Python runtime. Choose the tools runtime in "
                "Advanced settings and install its browser dependencies, then retry this saved site."
            )
    if isinstance(exc, ValueError) and message.startswith(
        "This site source and request exceed the selected model context."
    ):
        return (
            "This site exceeds the selected model context. Use a shorter "
            "request or increase context in Advanced settings."
        )
    return (
        "Could not finish the site. Open its saved project checks for "
        "details; your request and draft files were kept."
    )


def _valid_record(value: object) -> bool:
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("state"), str)
        or value["state"] not in {"working", "finished", "failed", "stopped"}
    ):
        return False
    try:
        canonical_id(value.get("id"))
        canonical_id(value.get("site_id"))
    except SiteJobError:
        return False
    return _timestamp(value.get("created_at")) and _timestamp(value.get("updated_at"))


def canonical_id(value: object) -> str:
    if not isinstance(value, str) or len(value) != UUID_TEXT_LENGTH:
        raise SiteJobError(400, "Choose a valid Sites identifier.")
    try:
        if str(UUID(value)) != value:
            raise ValueError()
    except ValueError:
        raise SiteJobError(400, "Use a canonical UUID Sites identifier.") from None
    return value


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
    ):
        self.config, self.api, self.store = config, api, store
        self.library = SiteLibrary(config.project_root)
        self.lock, self.other_busy, self.changed = lock, other_busy, changed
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
            except (ValueError, TypeError, AttributeError, RecursionError):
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
        except Exception:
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
        except Exception:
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
                except (ValueError, TypeError, RecursionError):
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
            except Exception:
                can_check = False
            try:
                can_recover = bool(self.recover_request(site_id))
            except Exception:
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
        allowed = {"title", "prompt", "request_id"} if site_id is None else {"prompt", "request_id"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise SiteJobError(400, "This Sites request has unsupported fields.")
        request_id = canonical_id(body.get("request_id"))
        prompt = body.get("prompt")
        title = body.get("title", "New site")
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
                        410,
                        "This old request was already accepted. Open its saved site instead of resending it.",
                    ) from None
            if self.is_busy() or self.other_busy():
                raise SiteJobError(409, "Finish or stop the current laptop task before building a site.")
            previous_version = self.library.get_site(site_id)["current_version_id"] if site_id else None
            now = time.time()
            job: dict = {
                "id": str(uuid4()),
                "site_id": site_id or request_id,
                "kind": "revise" if site_id else "create",
                "state": "working",
                "message": "Preparing the site build",
                "error": "",
                "version_id": None,
                "events": [],
                "created_at": now,
                "updated_at": now,
                "_request": {
                    "title": title.strip(),
                    "prompt": prompt.strip(),
                    "request_id": request_id,
                    "previous_version_id": previous_version,
                },
            }
            if operation == "checks":
                job["_request"].update(operation="checks", attempt_id=attempt_id)
                job["message"] = "Preparing checks for retained website files"
            with self.store.lock, self.store.db:
                for key, value in [
                    ("sites_job:" + job["id"], job),
                    ("sites_request:" + request_id, {"digest": digest, "job_id": job["id"]}),
                ]:
                    self.store.db.execute(
                        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value))
                    )
            try:
                if site_id is None:
                    self.library.create_site(title.strip(), prompt.strip(), site_id=request_id)
                task = Task(lambda event: self._event(job["id"], event))
                self._task, self._active_id = task, job["id"]
                self._active_record = deepcopy(job)
                self._thread = Thread(
                    target=self._run,
                    args=(job["id"], prompt.strip(), task),
                    name="naadan-sites-build",
                    daemon=True,
                )
                self._thread.start()
            except Exception:
                job.update(
                    state="failed",
                    message="The site build could not start.",
                    error="The site build could not start. Check saved storage and try a new request.",
                    updated_at=time.time(),
                )
                self._save(job)
                self.changed()
                raise
            # Keep bounded full job reports; request receipts remain as tombstones.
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
                    continue
            for _, key in sorted(records, reverse=True)[63:]:
                self.store.execute("DELETE FROM settings WHERE key=?", (key,))
        self.changed()
        return self.get_job(job["id"])

    def _event(self, identifier: str, event: dict) -> None:
        with self.lock:
            job = self._get_record(identifier)
            kind = str(event.get("kind", "log"))[:24]
            text = str(event.get("text", ""))
            if kind == "file":
                text = Path(text).name
            elif kind in {"site_status", "spec"}:
                text = "Project status updated." if kind == "site_status" else "Website plan prepared."
            elif kind == "tests":
                try:
                    report = json.loads(text)
                    checks = report.get("checks", {})
                    if not isinstance(checks, dict):
                        checks = {}
                    passed = sum(value is True for value in checks.values())
                    total = len(checks)
                    text = (
                        "Website checks passed"
                        if report.get("passed") is True
                        else "Website checks need changes"
                    )
                    if total:
                        text += f" · {passed} of {total} checks passed"
                    text += "."
                except (ValueError, TypeError, AttributeError, RecursionError):
                    text = "Website validation returned a report; open the project checks for details."
            elif kind == "state" and event.get("state") in {"failed", "stopped"}:
                text = (
                    "Build stopped; saved versions and draft files were kept."
                    if event["state"] == "stopped"
                    else (
                        "Build failed; open the project checks for details. Saved "
                        "versions and draft files were kept."
                    )
                )
            item = {
                "kind": kind,
                "text": text[:1200],
                "state": str(event.get("state", "working")),
                "timestamp": event.get("timestamp") if _timestamp(event.get("timestamp")) else time.time(),
            }
            job["events"] = (job["events"] + [item])[-40:]
            if kind == "state":
                job["message"] = text[:300]
            job["updated_at"] = time.time()
            self._save(job)
        self.changed()

    def _run(self, identifier: str, prompt: str, task: Task) -> None:
        try:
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
        except Exception as exc:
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

    def cancel(self, identifier: str) -> dict:
        with self.lock:
            job = self._get_record(identifier)
            if job["state"] == "working" and identifier == self._active_id and self._task is not None:
                Thread(target=self._task.cancel.stop, name="naadan-sites-stop", daemon=True).start()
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
