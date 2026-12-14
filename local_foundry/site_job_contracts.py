from __future__ import annotations

import math
from uuid import UUID

from local_foundry.feature_readiness import InfrastructureError

MAX_TIMESTAMP_SECONDS = 1000000000000.0
UUID_TEXT_LENGTH = 36
MAX_SITE_PROMPT_CHARS = 8000
MAX_SITE_PROMPT_BYTES = 32000
MAX_SITE_TITLE_CHARS = 80
FIRST_PRINTABLE_CODEPOINT = 32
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


class SiteJobError(RuntimeError):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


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
    if isinstance(exc, InfrastructureError):
        # Reconstruct from the bounded code; an exception attribute is mutable.
        return str(InfrastructureError(exc.code if isinstance(exc.code, str) else "worker"))
    if isinstance(exc, OSError):
        return str(InfrastructureError("storage"))
    message = exc.args[0] if len(exc.args) == 1 and isinstance(exc.args[0], str) else ""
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
