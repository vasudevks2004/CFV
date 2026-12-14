"""Headless worker entry for an explicit phone connection check or repair."""

from collections.abc import Callable

from local_foundry.diagnostics import log_unexpected


def run_connection_check(operation: Callable[[], dict]) -> dict:
    try:
        return operation()
    except Exception as exc:
        log_unexpected("phone.connection_check", exc)
        return {
            "ok": False,
            "error": "Could not complete the connection check. Check your Wi-Fi and try again.",
        }
