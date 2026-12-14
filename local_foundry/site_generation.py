"""Bounded planning and generation steps for a local Sites attempt."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

from jsonschema import Draft202012Validator

from local_foundry.events import State, Task
from local_foundry.feature_readiness import require_models
from local_foundry.site_build_prompts import PLAN_PROMPT, REPAIR_PROMPT, SOURCE_PROMPT
from local_foundry.site_build_results import finish_failed, finish_success, record_failure
from local_foundry.site_build_state import BuildState
from local_foundry.site_contracts import SITE_SPEC_SCHEMA, SOURCE_NAMES, _bundle, _checks_summary, _prompt
from local_foundry.workflow import FILES_SCHEMA

if TYPE_CHECKING:
    from local_foundry.sites import SiteBuilder


def _prepare(state: BuildState) -> None:
    builder, task = state.builder, state.task
    state.current = builder.library.get_site(state.site_id)
    state.attempt_id, state.attempt_folder = builder.library.begin_attempt(state.site_id, state.prompt)
    task.cancel.check()
    state.previous = (
        builder.library.get_bundle(state.site_id) if state.current["current_version_id"] else None
    )
    if task.state == State.IDLE:
        task.transition(State.WORKING, "Planning your website")
    else:
        task.emit("log", "Planning your website")
    task.emit("site_status", json.dumps(builder.library.get_site(state.site_id)))
    task.emit("log", "Checking local models and website tools before generation")
    if callable(getattr(builder.api, "get", None)):
        require_models(builder.config, builder.api, task.cancel)
    builder._prerequisites(state.folder)


def _plan(state: BuildState) -> None:
    builder, task = state.builder, state.task
    existing = (
        {
            "title": state.current["title"],
            "description": state.current["description"],
            "files": state.previous,
        }
        if state.previous
        else None
    )
    messages = [
        {"role": "system", "content": PLAN_PROMPT},
        {"role": "user", "content": json.dumps({"request": state.prompt, "existing_site": existing})},
    ]
    state.spec = builder.api.structured(
        builder.config.model,
        builder._context(messages),
        SITE_SPEC_SCHEMA,
        task.cancel,
        context=builder.config.context,
    )
    Draft202012Validator(SITE_SPEC_SCHEMA).validate(state.spec)
    task.cancel.check()
    builder.library._atomic_json(state.folder / "spec.json", state.spec)
    task.emit("spec", json.dumps(state.spec, ensure_ascii=False))
    state.history = [
        {"role": "system", "content": SOURCE_PROMPT},
        {
            "role": "user",
            "content": json.dumps(
                {"request": state.prompt, "spec": state.spec, "current_files": state.previous},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        },
    ]


def _generate_round(state: BuildState) -> dict | None:
    builder, task = state.builder, state.task
    task.cancel.check()
    task.emit("log", f"Writing and checking website version · attempt {state.rounds}/5")
    builder.library.update_attempt(state.site_id, state.identifier, rounds=state.rounds)
    bundle = builder.api.structured(
        builder.config.coder,
        builder._context(state.history),
        FILES_SCHEMA,
        task.cancel,
        context=builder.config.context,
    )
    Draft202012Validator(FILES_SCHEMA).validate(bundle)
    names = [item["path"] for item in bundle["files"]]
    if set(names) != set(SOURCE_NAMES) or len(names) != len(set(names)):
        raise ValueError("The model returned duplicate or missing website files.")
    sources = _bundle({item["path"]: item["content"] for item in bundle["files"]})
    task.cancel.check()
    candidate = builder.library._path(state.folder / f"round-{state.rounds}")
    builder.library.save_sources(candidate, sources)
    task.emit("log", "Checking local files, accessibility rules and browser behavior")
    state.final = builder.check(candidate, state.spec["acceptance"], task)
    task.cancel.check()
    infrastructure = builder._infrastructure_error(state.final)
    if infrastructure:
        builder.library._atomic_json(candidate / "checks.json", state.final)
        raise infrastructure
    builder.library._atomic_json(candidate / "checks.json", _checks_summary(state.final))
    task.emit("tests", json.dumps(_checks_summary(state.final)))
    if state.final.get("passed") is True:
        return finish_success(state, sources)
    builder.library.update_attempt(state.site_id, state.identifier, rounds=state.rounds, checks=state.final)
    state.history = state.history[:2] + [
        {"role": "assistant", "content": json.dumps(bundle, ensure_ascii=False)},
        {"role": "user", "content": REPAIR_PROMPT + json.dumps(_checks_summary(state.final))},
    ]
    return None


def run(self: SiteBuilder, site_id: str, prompt: str, task: Task) -> dict:
    state = BuildState(self, site_id, _prompt(prompt), task)
    self._cancel = task.cancel
    with self.library.build_guard(site_id):
        try:
            _prepare(state)
            _plan(state)
            for state.rounds in range(1, 6):
                result = _generate_round(state)
                if result is not None:
                    return result
            return finish_failed(state)
        finally:
            # Retain the draft without catching or suppressing an unexpected error.
            failure = sys.exception()
            if isinstance(failure, Exception):
                record_failure(state, failure)
