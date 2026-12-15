"""Profile-local assistant label. A missing setting means the first-use offer is still due."""

import json
import unicodedata

from local_foundry.storage import Store

DEFAULT_NAME = "Dot"
NAME_KEY = "assistant_name"
NAME_LIMIT = 24


def validate_name(value: str) -> str:
    name = unicodedata.normalize("NFC", value.strip())
    if not name or len(name) > NAME_LIMIT or not any(c.isalnum() for c in name):
        raise ValueError(f"Choose a name with 1 to {NAME_LIMIT} characters, including a letter or number.")
    # Preserve combining marks in names, including Malayalam. Reject markup and control characters.
    if any(unicodedata.category(c)[0] not in "LMN" and c not in " .-'’" for c in name):
        raise ValueError("Use letters, numbers, spaces, hyphens, periods or apostrophes.")
    return name


def display_name(store: Store) -> str:
    try:
        value = store.setting(NAME_KEY)
        return validate_name(value) if isinstance(value, str) else DEFAULT_NAME
    except (TypeError, ValueError):
        # Preserve malformed legacy data until the user explicitly renames the assistant.
        return DEFAULT_NAME


def first_offer(store: Store) -> bool:
    """Record the default when the page opens so ignoring the offer also counts as skipping."""
    with store.lock, store.db as db:
        result = db.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (NAME_KEY, json.dumps(DEFAULT_NAME))
        )
        return result.rowcount == 1


def rename(store: Store, text: str) -> str:
    name = validate_name(text)
    store.set_setting(NAME_KEY, name)
    return name
