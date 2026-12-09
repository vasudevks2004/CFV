"""Initialize the existing SQLite schema without changing migration order."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_foundry.storage import Store

SCHEMA_VERSION = 1


def initialize(self: Store, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    self.path = path.resolve()
    self.db = sqlite3.connect(path, check_same_thread=False)
    self.db.row_factory = sqlite3.Row
    self.lock = threading.RLock()
    current = int(self.db.execute("PRAGMA user_version").fetchone()[0])
    if current > SCHEMA_VERSION:
        self.db.close()
        raise ValueError(
            "This data was created by a newer naadan.ai. Use that version or restore a compatible backup."
        )
    existing_tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if (
        current < SCHEMA_VERSION
        and self.db.execute("SELECT name FROM sqlite_master WHERE name='conversations'").fetchone()
    ):
        self.backup(self._backup_name("before-migration"), validate=False)
    self.db.executescript((Path(__file__).parent / "assets/storage-schema.sql").read_text(encoding="utf-8"))
    if "message_search" not in existing_tables:
        self.db.execute("INSERT INTO message_search(message_search) VALUES('rebuild')")
    if "memory_search" not in existing_tables:
        self.db.execute("INSERT INTO memory_search(memory_search) VALUES('rebuild')")
    self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    self.db.commit()
    self.recover_interrupted()
