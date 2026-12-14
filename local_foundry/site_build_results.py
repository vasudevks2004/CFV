"""Publish checked versions and retain failed generation attempts without swallowing errors."""

import json
import time

from local_foundry.diagnostics import log_unexpected
from local_foundry.events import Cancelled, State
from local_foundry.feature_readiness import InfrastructureError, model_failure
from local_foundry.site_build_state import BuildState
from local_foundry.site_contracts import SOURCE_NAMES, _checks_summary
from local_foundry.webcheck import Preview


def finish_success(state: BuildState, sources: dict[str, str]) -> dict:
    builder, task = state.builder, state.task
    saved = builder.library.promote(
        state.site_id, state.identifier, sources, state.spec["summary"], state.final
    )
    builder.close_preview()
    preview_error = None
    try:
        builder.preview = Preview(
            builder.library.version_folder(state.site_id), public_files=set(SOURCE_NAMES)
        )
        task.emit("preview", builder.preview.url)
    except OSError:
        preview_error = (
            "The version is saved and checked, but its local preview could not start. Try Preview again."
        )
        task.emit("log", preview_error)
    task.emit("site_status", json.dumps(saved))
    task.transition(State.FINISHED, "Website version passed its checks and was saved")
    return {
        "site": saved,
        "passed": True,
        "version_id": saved["current_version_id"],
        "checks": _checks_summary(state.final),
        "seconds": time.monotonic() - state.started,
        "rounds": state.rounds,
        "preview_error": preview_error,
    }


def finish_failed(state: BuildState) -> dict:
    saved = state.builder.library.update_attempt(
        state.site_id,
        state.identifier,
        state="failed",
        rounds=state.rounds,
        error="The repair limit was reached. The draft is kept and the last checked version is unchanged.",
        checks=state.final,
    )
    state.task.emit("site_status", json.dumps(saved))
    state.task.transition(State.FAILED, "Website checks did not pass; the draft was kept")
    return {
        "site": saved,
        "passed": False,
        "version_id": saved["current_version_id"],
        "checks": _checks_summary(state.final),
        "seconds": time.monotonic() - state.started,
        "rounds": state.rounds,
    }


def record_failure(state: BuildState, exc: Exception) -> None:
    task = state.task
    stopped = isinstance(exc, Cancelled) or task.cancel.event.is_set()
    failure = InfrastructureError("storage", exc) if isinstance(exc, OSError) else model_failure(exc) or exc
    error = (
        "Stopped. Your draft is kept and the last checked version is unchanged."
        if stopped
        else failure.private_message()
        if isinstance(failure, InfrastructureError)
        else str(failure)[:2000]
    )
    if state.attempt_id is not None:
        try:
            saved = state.builder.library.update_attempt(
                state.site_id,
                state.attempt_id,
                state="stopped" if stopped else "failed",
                rounds=state.rounds,
                error=error,
                checks=state.final,
            )
            task.emit("site_status", json.dumps(saved))
        except OSError as checkpoint_error:
            # The accepted full request remains in the job journal.
            log_unexpected("sites.failure_checkpoint", checkpoint_error)
    if task.state not in {State.FINISHED, State.FAILED, State.STOPPED}:
        task.transition(
            State.STOPPED if stopped else State.FAILED,
            str(failure) if isinstance(failure, InfrastructureError) else error,
        )
    if stopped:
        raise Cancelled(error) from exc
    if failure is not exc:
        raise failure from exc
