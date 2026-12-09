"""Unexpected-error metadata only: never exception text, traceback or user data."""

import logging
import re

LOGGER = logging.getLogger("naadan.ai.diagnostics")
UNEXPECTED_FAILURE = "Something went wrong. Please try again."


def log_unexpected(event: str, error: BaseException) -> None:
    """Record a fixed event code and exception class without inspecting its contents."""
    context = event if re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", event) else "unexpected"
    name = type(error).__name__
    kind = name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) else "UnexpectedError"
    LOGGER.error("event=%s error_type=%s", context, kind)


def safe_ui_failure() -> str:
    """Use a fixed fallback for an unexpected error at a public entry boundary."""
    return UNEXPECTED_FAILURE


def log_expected(event: str, error: BaseException) -> None:
    """Record recoverable cleanup metadata at debug level without exception contents."""
    context = event if re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", event) else "expected"
    name = type(error).__name__
    kind = name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) else "ExpectedError"
    LOGGER.debug("event=%s error_type=%s", context, kind)
