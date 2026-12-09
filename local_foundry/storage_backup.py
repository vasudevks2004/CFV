"""Validated SQLite backups and atomic conversation exports."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from local_foundry.storage_schema import SCHEMA_VERSION

if TYPE_CHECKING:
    from local_foundry.storage import Store


def validate_backup(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("Choose an existing SQLite backup file.")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as database:
            if database.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("The backup failed its integrity check.")
            version = database.execute("PRAGMA user_version").fetchone()[0]
            if not 0 <= version <= SCHEMA_VERSION:
                raise ValueError("This backup requires a newer naadan.ai version.")
            required = {
                "conversations": {"id", "title"},
                "messages": {"id", "conversation_id", "role", "content", "status"},
                "settings": {"key", "value"},
                "memories": {"id", "content"},
            }
            for table, expected in required.items():
                actual = {row[1] for row in database.execute(f"PRAGMA table_info({table})")}
                if not expected <= actual:
                    raise ValueError("This file is not a compatible naadan.ai backup.")
            if database.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("The backup contains broken message references.")
            return {
                "ok": True,
                "schema_version": version,
                "conversations": database.execute("SELECT count(*) FROM conversations").fetchone()[0],
            }
    except sqlite3.Error as exc:
        raise ValueError("This file is not a readable naadan.ai backup.") from exc


def backup(self: Store, destination: Path, *, validate: bool = True) -> Path:
    destination = self._output_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + "." + uuid4().hex + ".tmp")
    try:
        with self.lock, closing(sqlite3.connect(temporary)) as target:
            self.db.backup(target)
        if validate:
            self.validate_backup(temporary)
        temporary.replace(destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)


def auto_backup(self: Store, keep: int = 7) -> Path:
    folder = self.path.parent / "backups"
    previous = sorted(folder.glob("daily-*.sqlite3")) if folder.exists() else []
    today = datetime.now(UTC).strftime("%Y%m%d")
    if previous and previous[-1].name.startswith(f"daily-{today}"):
        self.validate_backup(previous[-1])
        return previous[-1]
    result = self.backup(self._backup_name("daily"))
    for old in sorted(folder.glob("daily-*.sqlite3"))[: -max(1, keep)]:
        old.unlink()
    return result


def restore(self: Store, source: Path) -> Path:
    """Caller must pause phone access and finish all tasks before restoring."""
    from local_foundry.storage import Store

    self.validate_backup(Path(source))
    with self.lock:
        if self.db.execute("SELECT 1 FROM messages WHERE status='working' LIMIT 1").fetchone():
            raise RuntimeError("Finish or stop the current response before restoring data.")
        safety = self.backup(self._backup_name("before-restore"))
        # Migrate a private staged copy first. The source backup stays
        # untouched, and live services keep the same Store connection.
        with tempfile.TemporaryDirectory(prefix="naadan-restore-") as folder:
            staged = Path(folder) / "restored.sqlite3"
            with (
                closing(sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)) as database,
                closing(sqlite3.connect(staged)) as target,
            ):
                database.backup(target)
            recovered = Store(staged)
            try:
                recovered.db.backup(self.db)
            finally:
                recovered.close()
        self.db.commit()
        return safety


def export_conversations(self: Store, destination: Path, format: str = "json") -> Path:
    with self.lock:
        conversations = self.rows("SELECT id,title FROM conversations ORDER BY id")
        for conversation in conversations:
            conversation["messages"] = self.messages(conversation["id"])
        if format == "json":
            content = json.dumps(
                {
                    "app": "naadan.ai",
                    "schema_version": self.schema_version,
                    "conversations": conversations,
                },
                ensure_ascii=False,
                indent=2,
            )
        elif format == "markdown":
            lines = ["# naadan.ai conversations", ""]
            for conversation in conversations:
                lines.extend([f"## {conversation['title']}", ""])
                for message in conversation["messages"]:
                    lines.extend([f"### {message['role']} · {message['status']}", "", message["content"], ""])
            content = "\n".join(lines)
        else:
            raise ValueError("Choose json or markdown export.")
    destination = self._output_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + "." + uuid4().hex + ".tmp")
    try:
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)
