from __future__ import annotations

from datetime import UTC, datetime
from threading import RLock
from typing import TYPE_CHECKING, Any
from uuid import UUID

from local_foundry.feature_readiness import (
    InfrastructureError,
)
from local_foundry.workflow import CHECK_SCHEMA

if TYPE_CHECKING:
    pass

MAX_SITE_PROMPT_BYTES = 32000
SHA256_HEX_LENGTH = 64
MAX_REPAIR_ROUNDS = 5
MIN_PNG_BYTES = 33
MAX_SCREENSHOT_HEIGHT = 20000
MAX_SCREENSHOT_PIXELS = 20000000
SITE_HISTORY_PROMPT_CHARS = 2000
SOURCE_NAMES = ("index.html", "style.css", "app.js")
_ASSET_RULES = (
    "Available files are ONLY index.html, style.css and app.js. No photo, resume, font, attachment or "
    "backend service is supplied. Never invent resource paths or downloads. Represent missing photos, "
    "resumes and contact details as explicitly labelled HTML/CSS text placeholders. Do not simulate "
    "unavailable contact submission or downloads, or add inactive calls to action. Use real local section "
    "anchors; supplied web URLs may appear as text. "
)
MAX_FILE_BYTES = 100000
MAX_EXPORT_BYTES = 350000
MAX_PROMPT_CHARS = 8000
MAX_SITES = 200
MAX_VERSIONS = 100
MAX_METADATA_BYTES = 1024 * 1024
MAX_CAPTURE_BYTES = 10 * 1024 * 1024
_STATUSES = {"draft", "building", "ready", "failed", "stopped"}
_LOCK = RLock()
_ACTIVE: set[tuple[str, str]] = set()
SITE_SPEC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "minLength": 1, "maxLength": 80},
        "summary": {"type": "string", "minLength": 1, "maxLength": 600},
        "acceptance": {"type": "array", "minItems": 2, "maxItems": 6, "items": CHECK_SCHEMA},
    },
    "required": ["title", "summary", "acceptance"],
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _identifier(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Choose a valid saved site or version.")
    try:
        identifier = str(UUID(value))
    except (ValueError, AttributeError):
        raise ValueError("Choose a valid saved site or version.") from None
    if identifier != value:
        raise ValueError("Choose a valid saved site or version.")
    return identifier


def _plain(value: object, maximum: int, name: str, *, empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value:
        raise ValueError(f"{name} must be text of at most {maximum} characters.")
    result = value.strip()
    if not result and not empty:
        raise ValueError(f"Enter {name.lower()}.")
    try:
        result.encode("utf-8")
    except UnicodeError:
        raise ValueError(f"{name} must contain valid text.") from None
    return result


def _prompt(value: object) -> str:
    result = _plain(value, MAX_PROMPT_CHARS, "A website request")
    if len(result.encode("utf-8")) > MAX_SITE_PROMPT_BYTES:
        raise ValueError("This website request is too large. Use a shorter description.")
    return result


def _bundle(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != set(SOURCE_NAMES):
        raise ValueError("A site needs exactly index.html, style.css and app.js.")
    output = {}
    for name in SOURCE_NAMES:
        source = value[name]
        if not isinstance(source, str) or "\x00" in source or len(source.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"{name} exceeds the 100,000 byte source limit or is not valid text.")
        output[name] = source
    if not output["index.html"].strip():
        raise ValueError("The website needs a nonempty index.html.")
    return output


def _checks_summary(report: object) -> dict[str, Any]:
    if not isinstance(report, dict):
        return {"passed": False, "errors": ["No validation result was returned."]}
    reports = report.get("reports")
    summary: dict[str, Any] = {"passed": report.get("passed") is True}
    if isinstance(reports, dict):
        summary["checks"] = {
            str(name)[:60]: item.get("passed") is True
            for name, item in list(reports.items())[:12]
            if isinstance(item, dict)
        }
        failures = []
        for name, item in list(reports.items())[:12]:
            if isinstance(item, dict) and item.get("passed") is not True:
                detail = item.get("errors") or item.get("output") or "Check failed."
                if item.get("infrastructure_error"):
                    detail = str(InfrastructureError(str(item["infrastructure_error"])))
                failures.append(str(name)[:60] + ": " + str(detail)[:1200])
        if failures:
            summary["errors"] = failures[:8]
    elif report.get("errors"):
        summary["errors"] = [str(item)[:1200] for item in list(report["errors"])[:8]]
    return summary
