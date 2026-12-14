from __future__ import annotations

import hashlib
import json
from threading import Thread
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

from local_foundry.phone_models import MAX_PROMPT_CHARS, _APIError


def _request_fields(body: dict) -> tuple[str, str, int | None, str, str]:
    if set(body) - {"prompt", "request_id", "conversation_id", "mode"}:
        raise _APIError(400, "The phone chat request has unsupported fields.")
    prompt, request_id = body.get("prompt"), body.get("request_id")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise _APIError(400, "Enter a message of up to 12,000 characters.")
    if not isinstance(request_id, str):
        raise _APIError(400, "A UUID request identifier is required.")
    try:
        parsed_id = str(UUID(request_id))
    except ValueError:
        raise _APIError(400, "A UUID request identifier is required.") from None
    if parsed_id != request_id:
        raise _APIError(400, "Use a canonical UUID request identifier.")
    conversation = body.get("conversation_id")
    if conversation is not None and (type(conversation) is not int or not 0 < conversation < 2**63):
        raise _APIError(400, "Choose a valid conversation identifier.")
    mode = body.get("mode", "chat")
    if mode not in ("chat", "work"):
        raise _APIError(400, "Choose Chat or Work mode.")
    digest = hashlib.sha256(json.dumps([prompt, conversation, mode], ensure_ascii=False).encode()).hexdigest()
    return prompt, request_id, conversation, mode, digest


def _new_job(self: MobileBridge, body: dict) -> tuple[int, dict]:
    prompt, request_id, conversation, mode, digest = _request_fields(body)
    previous = self.store.phone_job(request_id=request_id)
    if previous is not None:
        if previous["digest"] != digest:
            raise _APIError(409, "This request identifier was already used for a different message.")
        job = self._jobs.get(previous["id"]) or self._saved_job(previous)
        self._cache_job(job)
        return 200, self._public_job(job)
    if self.is_busy() or self.desktop_busy():
        raise _APIError(409, "The laptop is working on another request. Try again when it is ready.")
    if conversation is not None and not self.store.rows(
        "SELECT id FROM conversations WHERE id=?", (conversation,)
    ):
        raise _APIError(404, "This conversation was not found.")
    try:
        row, admitted = self.store.accept_phone_job(
            request_id, digest, str(uuid4()), prompt.strip(), conversation, mode
        )
    except ValueError as exc:
        raise _APIError(409, str(exc)) from None
    except LookupError:
        raise _APIError(404, "This conversation was not found.") from None
    job = self._saved_job(row)
    self._cache_job(job)
    if not admitted:
        return 200, self._public_job(job)
    model, context = self.config.model, self.config.context
    job.thread = Thread(
        target=self._run_job, args=(job, model, context), name="naadan-phone-chat", daemon=True
    )
    try:
        job.thread.start()
    except RuntimeError:
        error = "The laptop could not start this response. Try a new request after freeing resources."
        self.store.checkpoint_phone_job(job.id, job.text, job.steps, state="failed", error=error)
        job.state, job.error = "failed", error
        raise _APIError(503, error) from None
    self.changed()
    return 202, self._public_job(job)
