from __future__ import annotations

import hmac
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import RLock, Thread

from local_foundry import (
    phone_admission,
    phone_binding,
    phone_credentials,
    phone_history,
    phone_routes,
    phone_worker,
)
from local_foundry.cancellation_worker import start as cancel_async
from local_foundry.config import Config
from local_foundry.mobile_identity import PhoneIdentity
from local_foundry.ollama import Ollama
from local_foundry.phone_http import _Handler as _Handler  # noqa: PLC0414
from local_foundry.phone_http import _Server as _Server  # noqa: PLC0414
from local_foundry.phone_limits import ConnectionBudget, SourceLimits
from local_foundry.phone_log import PhoneLog
from local_foundry.phone_models import CHECKPOINT_INTERVAL_SECONDS as CHECKPOINT_INTERVAL_SECONDS  # noqa: PLC0414
from local_foundry.phone_models import DEFAULT_HTTPS_PORT as DEFAULT_HTTPS_PORT  # noqa: PLC0414
from local_foundry.phone_models import MAX_BODY_BYTES as MAX_BODY_BYTES  # noqa: PLC0414
from local_foundry.phone_models import MAX_JOBS as MAX_JOBS  # noqa: PLC0414
from local_foundry.phone_models import MAX_PHONE_REQUEST_BYTES as MAX_PHONE_REQUEST_BYTES  # noqa: PLC0414
from local_foundry.phone_models import MAX_PHONE_STEP_TITLE_CHARS as MAX_PHONE_STEP_TITLE_CHARS  # noqa: PLC0414
from local_foundry.phone_models import MAX_PHONE_WORK_STEPS as MAX_PHONE_WORK_STEPS  # noqa: PLC0414
from local_foundry.phone_models import MAX_PROMPT_CHARS as MAX_PROMPT_CHARS  # noqa: PLC0414
from local_foundry.phone_models import MAX_REPLY_CHARS as MAX_REPLY_CHARS  # noqa: PLC0414
from local_foundry.phone_models import MAX_TCP_PORT as MAX_TCP_PORT  # noqa: PLC0414
from local_foundry.phone_models import SOCKET_TIMEOUT as SOCKET_TIMEOUT  # noqa: PLC0414
from local_foundry.phone_models import STOP_TIMEOUT as STOP_TIMEOUT  # noqa: PLC0414
from local_foundry.phone_models import ConnectionInfo as ConnectionInfo  # noqa: PLC0414
from local_foundry.phone_models import _APIError as _APIError  # noqa: PLC0414
from local_foundry.phone_models import _Job as _Job  # noqa: PLC0414
from local_foundry.phone_models import _serialized_binding as _serialized_binding  # noqa: PLC0414
from local_foundry.site_jobs import SiteJobs
from local_foundry.storage import Store


class MobileBridge:
    def __init__(
        self,
        api: Ollama,
        store: Store,
        config: Config,
        *,
        desktop_busy: Callable[[], bool] | None = None,
        changed: Callable[[], None] | None = None,
        indicator: Callable[[str], None] | None = None,
        runtime_status: Callable[[], dict] | None = None,
    ) -> None:
        self.api, self.store, self.config = api, store, config
        self.desktop_busy = desktop_busy or (lambda: False)
        self.changed = changed or (lambda: None)
        self.indicator = indicator or (lambda value: None)
        self.runtime_status = runtime_status
        self._lock = RLock()
        self._binding_lock = RLock()
        self._server: _Server | None = None
        self._server_thread: Thread | None = None
        self._token = ""
        self._credential_generation = 0
        self.source_limits = SourceLimits()
        self.connection_budget = ConnectionBudget()
        self.audit = PhoneLog(self.config.home / "logs")
        self._allowed_hosts: set[str] = set()
        self._jobs: OrderedDict[str, _Job] = OrderedDict()
        self._requests: dict[str, tuple[str, str]] = {}
        self.store.recover_interrupted(phone_only=True)
        self.info: ConnectionInfo | None = None
        self.identity = PhoneIdentity(self.config.home / "mobile")
        self.last_seen: float | None = None
        self.sites = SiteJobs(
            config,
            api,
            store,
            self._lock,
            other_busy=lambda: (
                self.desktop_busy()
                or any(job.thread and job.thread.is_alive() for job in self._jobs.values())
            ),
            changed=self.changed,
            notify=self.indicator,
        )

    def note_phone_seen(self) -> None:
        with self._lock:
            first = self.last_seen is None
            self.last_seen = time.time()
        if first:
            self.changed()

    def reset_pairing(self) -> None:
        with self._lock:
            if self.running or self.is_busy():
                raise RuntimeError("Stop phone access before forgetting paired phones.")
            self.identity.reset()
            self.last_seen = None

    @property
    def running(self) -> bool:
        with self._lock:
            return self._server is not None and bool(self._token)

    def is_busy(self) -> bool:
        with self._lock:
            return (
                any(job.thread and job.thread.is_alive() for job in self._jobs.values())
                or self.sites.is_busy()
            )

    def replace_api(self, api: Ollama) -> None:
        with self._lock:
            if self.is_busy():
                raise RuntimeError("Wait for the phone response to finish before changing the local service.")
            self.api = api
            self.sites.api = api

    def cancel_active(self) -> bool:
        with self._lock:
            jobs = [job for job in self._jobs.values() if job.thread and job.thread.is_alive()]
        for job in jobs:
            cancel_async(job.cancel, self.indicator, name="naadan-phone-stop")
        return self.sites.cancel_active() or bool(jobs)

    def delete_conversation(self, conversation: int) -> bool:
        with self._lock:
            if self.is_busy() or self.desktop_busy():
                raise RuntimeError("Finish or stop the current task before deleting a conversation.")
            if not self.store.delete_conversation(conversation):
                return False
            removed = {key for key, job in self._jobs.items() if job.conversation_id == conversation}
            self._jobs = OrderedDict((key, job) for key, job in self._jobs.items() if key not in removed)
            self._requests = {key: value for key, value in self._requests.items() if value[1] not in removed}
        self.changed()
        return True

    @contextmanager
    def desktop_guard(self) -> Iterator[None]:
        """Reserve the check/start or check/reconfigure boundary for the GUI."""
        with self._lock:
            if self.is_busy():
                raise RuntimeError("Wait for the phone response to finish before starting another task.")
            yield

    @_serialized_binding
    def start(self, host: str, port: int = 8765) -> ConnectionInfo:
        return phone_binding.start(self, host, port)

    def _authenticate(self, value: str) -> int:
        with self._lock:
            expected = "Bearer " + self._token
            valid = bool(self._token) and value.isascii() and hmac.compare_digest(value, expected)
            generation = self._credential_generation
        if not valid:
            raise _APIError(401, "Pair this phone with the laptop again.")
        return generation

    def _public_job(self, job: _Job) -> dict:
        return phone_history._public_job(self, job)

    @staticmethod
    def _saved_job(row: dict) -> _Job:
        return phone_history._saved_job(row)

    def _cache_job(self, job: _Job) -> None:
        return phone_history._cache_job(self, job, maximum=MAX_JOBS)

    def _checkpoint(self, job: _Job, *, force: bool = False) -> None:
        return phone_history._checkpoint(self, job, force=force)

    def _route(
        self, method: str, path: str, body: dict | None, *, expected_generation: int | None = None
    ) -> tuple[int, dict]:
        return phone_routes._route(self, method, path, body, expected_generation=expected_generation)

    def _route_sites(self, method: str, path: str, body: dict | None) -> tuple[int, dict]:
        return phone_routes._route_sites(self, method, path, body)

    def _set_preferences(self, body: dict) -> tuple[int, dict]:
        return phone_routes._set_preferences(self, body)

    def _conversation(self, conversation: int) -> dict:
        return phone_history._conversation(self, conversation)

    def _work_metadata(self, conversation: int) -> dict | None:
        return phone_history._work_metadata(self, conversation)

    def _new_job(self, body: dict) -> tuple[int, dict]:
        return phone_admission._new_job(self, body)

    def _history(self, conversation: int, context: int) -> list[dict]:
        return phone_history._history(self, conversation, context)

    def _run_job(self, job: _Job, model: str, context: int) -> None:
        return phone_worker._run_job(self, job, model, context)

    @_serialized_binding
    def rebind(self, host: str) -> ConnectionInfo:
        return phone_binding.rebind(self, host)

    @_serialized_binding
    def rotate_credential(self) -> ConnectionInfo:
        return phone_credentials.rotate(self)

    @_serialized_binding
    def renew_certificate(self, host: str, port: int = 8765) -> ConnectionInfo:
        return phone_credentials.renew(self, host, port)

    @_serialized_binding
    def stop(self) -> None:
        return phone_binding.stop(self)

    def close(self) -> None:
        # Revoke network admission before waiting for Sites. Otherwise a phone
        # could start a new build after Sites was joined but before store close.
        self.stop()
        self.sites.close()
        self.audit.close()
