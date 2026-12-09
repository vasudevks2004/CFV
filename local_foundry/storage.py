import json
import sqlite3
from _thread import RLock
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from local_foundry import storage_backup, storage_phone, storage_schema
from local_foundry.diagnostics import log_unexpected
from local_foundry.security import Approvals

SCHEMA_VERSION = storage_schema.SCHEMA_VERSION
INTERRUPTED = (
    "Interrupted when naadan.ai restarted. Your saved partial response is available; retry as a new request."
)


class Store:
    path: Path
    db: sqlite3.Connection
    lock: RLock

    def __init__(self, path: Path) -> None:
        initialized = False
        try:
            self._initialize(path)
            initialized = True
        finally:
            if not initialized:
                database = getattr(self, "db", None)
                if database is not None:
                    database.close()

    def _initialize(self, path: Path) -> None:
        storage_schema.initialize(self, path)

    @property
    def schema_version(self) -> int:
        with self.lock:
            return int(self.db.execute("PRAGMA user_version").fetchone()[0])

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="milliseconds")

    def _backup_name(self, reason: str) -> Path:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        return self.path.parent / "backups" / f"{reason}-{stamp}-{uuid4().hex[:8]}.sqlite3"

    def execute(self, sql: str, args: tuple = ()) -> int:
        with self.lock, self.db:
            cursor = self.db.execute(sql, args)
            return cursor.lastrowid or 0

    def rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, args)]

    def conversation(self, title: str = "New conversation") -> int:
        with self.lock, self.db:
            cursor = self.db.execute("INSERT INTO conversations(title) VALUES(?)", (title[:100],))
            assert cursor.lastrowid is not None  # noqa: S101 -- SQLite transaction invariant.
            self._initialize_answer_preferences(cursor.lastrowid)
            return cursor.lastrowid

    def _initialize_answer_preferences(self, conversation_id: int) -> None:
        # Called inside the same admission transaction. Defaults are a snapshot,
        # so changing defaults later cannot rewrite an existing chat's choices.
        from local_foundry.answer_preferences import DEFAULT_KEY, PROFILE_PREFIX, initial_record

        values = {}
        for row in self.db.execute(
            "SELECT key,value FROM settings WHERE key IN (?,?)", (DEFAULT_KEY, "explanation_style")
        ):
            try:
                values[row["key"]] = json.loads(row["value"])
            except (ValueError, TypeError) as error:
                log_unexpected("storage.preference_default", error)
        record = initial_record(values.get(DEFAULT_KEY), values.get("explanation_style"))
        self.db.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
            (PROFILE_PREFIX + str(conversation_id), json.dumps(record)),
        )

    def _name_empty_conversation(self, conversation_id: int, prompt: str) -> None:
        self.db.execute(
            "UPDATE conversations SET title=? WHERE id=? AND title='New conversation' "
            "AND NOT EXISTS(SELECT 1 FROM messages WHERE conversation_id=?)",
            (prompt[:100], conversation_id, conversation_id),
        )

    def message(self, conversation: int, role: str, content: str, status: str = "finished") -> int:
        return self.execute(
            "INSERT INTO messages(conversation_id,role,content,status) VALUES(?,?,?,?)",
            (conversation, role, content, status),
        )

    def begin_response(self, conversation_id: int, source: str = "desktop") -> int:
        return self.message(conversation_id, "assistant", "", "working")

    def accept_desktop(self, conversation_id: int | None, prompt: str) -> tuple[int, int]:
        """Commit the prompt and response placeholder together before clearing UI."""
        draft_key = "desktop:new" if conversation_id is None else f"desktop:chat:{conversation_id}"
        with self.lock, self.db:
            if conversation_id is None:
                cursor = self.db.execute("INSERT INTO conversations(title) VALUES(?)", (prompt[:100],))
                assert cursor.lastrowid is not None  # noqa: S101 -- SQLite transaction invariant.
                conversation_id = cursor.lastrowid
                self._initialize_answer_preferences(conversation_id)
            elif not self.db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone():
                raise ValueError("This conversation was deleted. Start a new chat.")
            self._name_empty_conversation(conversation_id, prompt)
            self.db.execute(
                "INSERT INTO messages(conversation_id,role,content,status) VALUES(?,?,?,?)",
                (conversation_id, "user", prompt, "finished"),
            )
            response = self.db.execute(
                "INSERT INTO messages(conversation_id,role,content,status) VALUES(?,?,?,?)",
                (conversation_id, "assistant", "", "working"),
            )
            self.db.execute("DELETE FROM drafts WHERE key IN ('desktop', ?)", (draft_key,))
            assert response.lastrowid is not None  # noqa: S101 -- SQLite transaction invariant.
            return conversation_id, response.lastrowid

    def checkpoint_response(self, message_id: int, text: str) -> None:
        self.execute(
            "UPDATE messages SET content=? WHERE id=? AND role='assistant' AND status='working'",
            (text, message_id),
        )

    def finish_response(self, message_id: int, text: str, status: str = "finished") -> None:
        if status not in {"finished", "stopped", "failed"}:
            raise ValueError("Choose a terminal response status.")
        self.execute(
            "UPDATE messages SET content=?,status=? WHERE id=? AND role='assistant'",
            (text, status, message_id),
        )

    def recover_interrupted(self, *, phone_only: bool = False) -> int:
        """Called only after acquiring ownership of this app's database."""
        with self.lock, self.db:
            condition = " AND id IN (SELECT message_id FROM phone_jobs)" if phone_only else ""
            count = self.db.execute(
                "SELECT count(*) FROM messages WHERE status='working'" + condition  # noqa: S608 -- Fixed clause.
            ).fetchone()[0]
            self.db.execute(
                "UPDATE messages SET status='stopped' WHERE status='working'" + condition  # noqa: S608
            )
            rows = self.db.execute("SELECT id,steps FROM phone_jobs WHERE state='working'").fetchall()
            for row in rows:
                steps = json.loads(row["steps"])
                for step in steps:
                    if step.get("state") in {"working", "queued"}:
                        step["state"] = "stopped"
                self.db.execute(
                    "UPDATE phone_jobs SET state='stopped',error=?,steps=?,updated_at=? WHERE id=?",
                    (INTERRUPTED, json.dumps(steps), self._now(), row["id"]),
                )
            return cast(int, count)

    def save_draft(self, key: str, text: str, conversation_id: int | None = None, mode: str = "chat") -> None:
        if not text:
            self.delete_draft(key)
            return
        self.execute(
            "INSERT INTO drafts(key,text,conversation_id,mode,updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET text=excluded.text,conversation_id=excluded.conversation_id,"
            "mode=excluded.mode,updated_at=excluded.updated_at",
            (key, text, conversation_id, mode, self._now()),
        )

    def load_draft(self, key: str) -> dict | None:
        rows = self.rows("SELECT text,conversation_id,mode,updated_at FROM drafts WHERE key=?", (key,))
        return rows[0] if rows else None

    def delete_draft(self, key: str) -> None:
        self.execute("DELETE FROM drafts WHERE key=?", (key,))

    def phone_job(self, *, job_id: str | None = None, request_id: str | None = None) -> dict | None:
        return storage_phone.phone_job(self, job_id=job_id, request_id=request_id)

    def accept_phone_job(
        self, request_id: str, digest: str, job_id: str, prompt: str, conversation_id: int | None, mode: str
    ) -> tuple[dict, bool]:
        return storage_phone.accept_phone_job(self, request_id, digest, job_id, prompt, conversation_id, mode)

    def checkpoint_phone_job(
        self, job_id: str, text: str, steps: list[dict], *, state: str = "working", error: str = ""
    ) -> None:
        storage_phone.checkpoint_phone_job(self, job_id, text, steps, state=state, error=error)

    def messages(self, conversation: int) -> list[dict]:
        return self.rows(
            "SELECT role,content,status FROM messages WHERE conversation_id=? ORDER BY id", (conversation,)
        )

    def delete_conversation(self, conversation: int) -> bool:
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation,)).fetchone() is None:
                return False
            self.db.execute(
                "INSERT OR IGNORE INTO deleted_requests(request_id) SELECT request_id FROM phone_jobs "
                "WHERE conversation_id=?",
                (conversation,),
            )
            self.db.execute("DELETE FROM messages WHERE conversation_id=?", (conversation,))
            keys = tuple(
                prefix + str(conversation)
                for prefix in (
                    "answer_preferences:chat:",
                    "work_result:",
                    "work_steps:",
                    "work_result_message:",
                )
            )
            self.db.execute("DELETE FROM settings WHERE key IN (?,?,?,?)", keys)
            self.db.execute("DELETE FROM conversations WHERE id=?", (conversation,))
            return True

    def setting(self, key: str, default: Any = None) -> Any:
        rows = self.rows("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, key: str, value: object) -> None:
        self.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value)))

    @staticmethod
    def validate_backup(path: Path) -> dict:
        return storage_backup.validate_backup(path)

    def backup(self, destination: Path, *, validate: bool = True) -> Path:
        return storage_backup.backup(self, destination, validate=validate)

    def auto_backup(self, keep: int = 7) -> Path:
        return storage_backup.auto_backup(self, keep)

    def restore(self, source: Path) -> Path:
        return storage_backup.restore(self, source)

    def export_conversations(self, destination: Path, format: str = "json") -> Path:
        return storage_backup.export_conversations(self, destination, format)

    def _output_path(self, destination: Path) -> Path:
        destination = Path(destination).resolve()
        protected = {self.path, *(Path(str(self.path) + suffix) for suffix in ("-wal", "-shm", "-journal"))}
        if destination in protected:
            raise ValueError("Choose a destination separate from the live database and its journal files.")
        return destination

    def remember(self, content: str, approvals: Approvals, token: str, item_id: int | None = None) -> int:
        payload = {"content": content, "id": item_id}
        approvals.consume(token, "memory_write", payload)
        if item_id is None:
            return self.execute("INSERT INTO memories(content) VALUES(?)", (content,))
        self.execute("UPDATE memories SET content=? WHERE id=?", (content, item_id))
        return item_id

    def forget(self, item_id: int, approvals: Approvals, token: str) -> None:
        approvals.consume(token, "memory_delete", {"id": item_id})
        self.execute("DELETE FROM memories WHERE id=?", (item_id,))

    def close(self) -> None:
        self.db.close()
