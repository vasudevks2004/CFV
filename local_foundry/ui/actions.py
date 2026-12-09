"""Explicit registry of the small desktop Qt adapters."""

from local_foundry.ui.adapters import (
    backups,
    chat_submit,
    drafts,
    history,
    jobs,
    lifecycle,
    memory,
    navigation,
    phone_access,
    phone_lifecycle,
    preferences,
    readiness,
    recipes,
    releases,
    responses,
    runtime_status,
    settings,
    sites_actions,
    sites_results,
    sites_status,
    updates,
    visuals,
    work_results,
    workspace,
)
from local_foundry.ui.bindings import CompatBindings


def register_actions(bindings: CompatBindings) -> None:
    for module in (
        backups,
        chat_submit,
        drafts,
        history,
        jobs,
        lifecycle,
        memory,
        navigation,
        phone_access,
        phone_lifecycle,
        preferences,
        readiness,
        recipes,
        releases,
        responses,
        runtime_status,
        settings,
        sites_actions,
        sites_results,
        sites_status,
        updates,
        visuals,
        work_results,
        workspace,
    ):
        bindings.register(module.ACTIONS)
