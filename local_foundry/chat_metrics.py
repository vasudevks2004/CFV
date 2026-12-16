"""Save only the latest real generation rate per local chat model."""

import math
import sqlite3

from local_foundry.diagnostics import log_unexpected

_KEY = "last_local_chat_speed"
_MODEL_LIMIT = 24
_MODEL_NAME_LIMIT = 128


def positive_number(value: object) -> float | None:
    if not isinstance(value, (float, int)) or isinstance(value, bool):
        return None
    try:
        return float(value) if value > 0 and math.isfinite(value) else None
    except OverflowError:
        return None


def _saved(store) -> dict:
    if store is None:
        return {}
    entries = store.setting(_KEY, {})
    return entries if isinstance(entries, dict) else {}


def saved_speed(store, model: str) -> float | None:
    try:
        return positive_number(_saved(store).get(model))
    except (sqlite3.Error, OSError) as error:
        log_unexpected("chat_metrics.read", error)
        return None


def record_speed(store, model: str, speed: float) -> None:
    if store is None or not isinstance(model, str) or not 0 < len(model) <= _MODEL_NAME_LIMIT:
        return
    try:
        entries = _saved(store)
        entries.pop(model, None)
        entries[model] = speed
        store.set_setting(_KEY, dict(list(entries.items())[-_MODEL_LIMIT:]))
    except (sqlite3.Error, OSError) as error:
        log_unexpected("chat_metrics.write", error)
