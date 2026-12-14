"""Rotating local JSON metadata with a closed schema and no request data."""

import json
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import RLock

from local_foundry.diagnostics import log_expected

LOG_BYTES = 256 * 1024
LOG_BACKUPS = 3
MIN_STATUS = 100
MAX_STATUS = 599
EVENTS = frozenset(
    {
        "connection_limit",
        "unauthenticated_limit",
        "tls_error",
        "transport_error",
        "auth_failed",
        "auth_locked",
        "rate_limited",
        "source_capacity",
        "request_completed",
        "request_rejected",
        "response_disconnected",
        "credential_rotated",
        "certificate_renewed",
        "invalid_event",
    }
)


class _Handler(RotatingFileHandler):
    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802 -- logging API
        error = sys.exception()
        if error is not None:
            log_expected("phone.audit_unavailable", error)


class PhoneLog:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._logger = logging.Logger("naadan.ai.phone", logging.INFO)
        self._logger.propagate = False
        self._lock = RLock()

    def open(self) -> None:
        with self._lock:
            if self._logger.handlers:
                return
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            handler = _Handler(
                self.folder / "phone-bridge.jsonl",
                maxBytes=LOG_BYTES,
                backupCount=LOG_BACKUPS,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)

    def record(self, event: str, status: int = 0, count: int = 1) -> None:
        event = event if event in EVENTS else "invalid_event"
        status = status if type(status) is int and MIN_STATUS <= status <= MAX_STATUS else 0
        count = max(0, min(1000000, count)) if type(count) is int else 0
        with self._lock:
            self._logger.info(json.dumps({"event": event, "status": status, "count": count}))

    def close(self) -> None:
        with self._lock:
            for handler in list(self._logger.handlers):
                self._logger.removeHandler(handler)
                handler.close()
