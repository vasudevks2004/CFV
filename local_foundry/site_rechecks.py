"""Recheck retained website sources without regenerating them."""

from __future__ import annotations

import json
import sys
import time
from typing import TYPE_CHECKING

from local_foundry.diagnostics import log_unexpected
from local_foundry.events import Cancelled, State, Task
from local_foundry.feature_readiness import InfrastructureError
from local_foundry.site_build_state import BuildState
from local_foundry.site_contracts import _checks_summary

if TYPE_CHECKING:
    from local_foundry.sites import SiteBuilder


def _prepare_checks(state: BuildState, material: dict) -> None:
    builder, task = state.builder, state.task
    state.attempt_id, state.attempt_folder = builder.library.begin_attempt(state.site_id, material["prompt"])
    state.rounds = 1
    task.transition(State.WORKING, "Retrying checks on the retained website files")
    task.cancel.check()
    builder.library._atomic_json(state.folder / "spec.json", material["spec"])
    candidate = state.folder / "round-1"
    builder.library.save_sources(candidate, material["sources"])
    builder.library.update_attempt(state.site_id, state.identifier, rounds=1)
    task.emit("log", "Checking website tools; generation is not repeated")
    builder._prerequisites(state.folder)
    state.final = builder.check(candidate, material["spec"]["acceptance"], task)
    task.cancel.check()
    builder.library._atomic_json(candidate / "checks.json", state.final)
    infrastructure = builder._infrastructure_error(state.final)
    if infrastructure:
        raise infrastructure
    task.emit("tests", json.dumps(_checks_summary(state.final)))


def _finish_checks(state: BuildState, material: dict) -> dict:
    builder, task = state.builder, state.task
    if state.final.get("passed") is True:
        saved = builder.library.promote(
            state.site_id, state.identifier, material["sources"], material["spec"]["summary"], state.final
        )
        task.emit("site_status", json.dumps(saved))
        task.transition(State.FINISHED, "Retained website files passed checks and were saved")
    else:
        saved = builder.library.update_attempt(
            state.site_id,
            state.identifier,
            state="failed",
            rounds=1,
            checks=state.final,
            error="The retained website files did not pass checks. Revise the request to repair the source.",
        )
        task.emit("site_status", json.dumps(saved))
        task.transition(
            State.FAILED, "Retained files need changes; the previous checked version is unchanged"
        )
    return {
        "passed": state.final.get("passed") is True,
        "site": saved,
        "version_id": saved["current_version_id"] if state.final.get("passed") is True else None,
        "checks": _checks_summary(state.final),
        "seconds": time.monotonic() - state.started,
        "rounds": 1,
    }


def _record_failure(state: BuildState, exc: Exception) -> None:
    task = state.task
    stopped = isinstance(exc, Cancelled) or task.cancel.event.is_set()
    failure = InfrastructureError("storage", exc) if isinstance(exc, OSError) else exc
    if state.attempt_id is not None:
        try:
            state.builder.library.update_attempt(
                state.site_id,
                state.attempt_id,
                state="stopped" if stopped else "failed",
                rounds=1,
                checks=state.final,
                error="Stopped; retained files were kept."
                if stopped
                else failure.private_message()
                if isinstance(failure, InfrastructureError)
                else str(failure),
            )
        except OSError as checkpoint_error:
            log_unexpected("sites.retry_checkpoint", checkpoint_error)
    if task.state not in {State.FINISHED, State.FAILED, State.STOPPED}:
        task.transition(
            State.STOPPED if stopped else State.FAILED,
            "Checks stopped; retained files were kept." if stopped else str(failure),
        )
    if stopped:
        raise Cancelled("Checks stopped; retained files were kept.") from exc
    if failure is not exc:
        raise failure from exc


def retry_checks(self: SiteBuilder, site_id: str, attempt_id: str, task: Task) -> dict:
    """Recheck a retained candidate without asking a model to regenerate it."""
    self._cancel = task.cancel
    started = time.monotonic()
    with self.library.build_guard(site_id):
        material = self.library.retained_attempt(site_id, attempt_id)
        state = BuildState(self, site_id, material["prompt"], task, started=started)
        try:
            _prepare_checks(state, material)
            return _finish_checks(state, material)
        finally:
            failure = sys.exception()
            if isinstance(failure, Exception):
                _record_failure(state, failure)
