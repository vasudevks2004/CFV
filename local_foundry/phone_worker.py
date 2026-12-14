from __future__ import annotations

from typing import TYPE_CHECKING

from local_foundry.answer_preferences import (
    finish_chat_answer,
    prepare_chat,
)
from local_foundry.diagnostics import log_unexpected
from local_foundry.events import Cancelled
from local_foundry.teaching import build_chat_messages
from local_foundry.work_tasks import WorkRunner

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

from local_foundry.phone_models import MAX_REPLY_CHARS, _Job


def _run_work(self: MobileBridge, job: _Job, model: str, context: int) -> None:

    def progress(steps: list[dict]) -> None:
        with self._lock:
            job.steps = steps
            self._checkpoint(job, force=True)
        self.changed()

    def update_text(content: str) -> None:
        with self._lock:
            job.text = content
            self._checkpoint(job)

    prompt = self.store.rows(
        "SELECT content FROM messages WHERE conversation_id=? AND role='user' ORDER BY id DESC LIMIT 1",
        (job.conversation_id,),
    )[0]["content"]
    WorkRunner(self.api, model, context, self.config.project_root).run(
        prompt, job.cancel, identifier=job.id, progress=progress, text=update_text
    )


def _run_chat(self: MobileBridge, job: _Job, model: str, context: int) -> None:
    history = self._history(job.conversation_id, context)
    prompt = next((item["content"] for item in reversed(history) if item["role"] == "user"), "")
    prepared = prepare_chat(self.store, job.conversation_id, prompt, history)
    if prepared["question"]:
        with self._lock:
            job.text = prepared["question"]
    else:
        history = build_chat_messages(prepared["messages"], profile=prepared["profile"])
        for chunk in self.api.stream(model, history, job.cancel, context):
            job.cancel.check()
            text = chunk.get("message", {}).get("content", "")
            if not isinstance(text, str):
                raise ValueError("Invalid local response")
            with self._lock:
                if len(job.text) + len(text) > MAX_REPLY_CHARS:
                    raise ValueError("Local response limit")
                job.text += text
                self._checkpoint(job)
        completed = finish_chat_answer(job.text, prepared["effective_prompt"], history, prepared["profile"])
        if len(completed) <= MAX_REPLY_CHARS:
            with self._lock:
                job.text = completed


def _run_job(self: MobileBridge, job: _Job, model: str, context: int) -> None:
    try:
        self.indicator("PHONE · local response in progress")
        if job.mode == "work":
            _run_work(self, job, model, context)
        else:
            _run_chat(self, job, model, context)
        job.cancel.check()
        state, error = "finished", ""
    except Exception as exc:
        log_unexpected("phone.response", exc)
        stopped = isinstance(exc, Cancelled) or job.cancel.event.is_set()
        state = "stopped" if stopped else "failed"
        error = (
            "Stopped on your phone."
            if stopped
            else "The laptop could not complete this response. Check the local model and try again."
        )
    try:
        # Save before publishing the terminal state, so a completed poll is
        # consistent with conversation history and desktop refresh.
        with self._lock:
            for step in job.steps:
                if step["state"] == "working":
                    step["state"] = state
            self.store.checkpoint_phone_job(job.id, job.text, job.steps, state=state, error=error)
            job.state, job.error = state, error
        self.changed()
    except Exception as exc:
        log_unexpected("phone.checkpoint", exc)
        # A disk failure must never publish a false "finished" result. The
        # durable working row will recover as interrupted on next startup.
        with self._lock:
            job.state = "failed"
            job.error = "The response could not be saved. Check free disk space before trying again."
        self.changed()
    finally:
        self.indicator("OFFLINE · local processing")
