import json
import sqlite3
import tempfile
import threading
from contextlib import closing, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from local_foundry.security import Approvals

SCHEMA_VERSION = 1
INTERRUPTED = (
    "Interrupted when naadan.ai restarted. Your saved partial response is available; retry as a new request."
)


class Store:
    def __init__(self, path: Path) -> None:
        try:
            self._initialize(path)
        except BaseException:
            database = getattr(self, "db", None)
            if database is not None:
                database.close()
            raise

    def _initialize(self, path: Path) -> None:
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
        existing_tables = {
            row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if (
            current < SCHEMA_VERSION
            and self.db.execute("SELECT name FROM sqlite_master WHERE name='conversations'").fetchone()
        ):
            self.backup(self._backup_name("before-migration"), validate=False)
        self.db.executescript(
            "\n"
            "            PRAGMA journal_mode=WAL;\n"
            "            PRAGMA foreign_keys=ON;\n"
            "            CREATE TABLE IF NOT EXISTS conversations(id INTEGER "
            "PRIMARY KEY, title TEXT NOT NULL);\n"
            "            CREATE TABLE IF NOT EXISTS messages(id INTEGER "
            "PRIMARY KEY, conversation_id INTEGER NOT NULL\n"
            "              REFERENCES conversations(id), role TEXT NOT NULL, "
            "content TEXT NOT NULL, status TEXT NOT NULL);\n"
            "            CREATE VIRTUAL TABLE IF NOT EXISTS message_search "
            "USING fts5(content, content=messages, content_rowid=id);\n"
            "            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER "
            "INSERT ON messages BEGIN\n"
            "              INSERT INTO message_search(rowid,content) "
            "VALUES(new.id,new.content); END;\n"
            "            CREATE TRIGGER IF NOT EXISTS messages_ad AFTER "
            "DELETE ON messages BEGIN\n"
            "              INSERT INTO message_search(message_search,rowid,con"
            "tent) VALUES('delete',old.id,old.content); END;\n"
            "            CREATE TRIGGER IF NOT EXISTS messages_au AFTER "
            "UPDATE OF content ON messages BEGIN\n"
            "              INSERT INTO message_search(message_search,rowid,con"
            "tent) VALUES('delete',old.id,old.content);\n"
            "              INSERT INTO message_search(rowid,content) "
            "VALUES(new.id,new.content); END;\n"
            "            CREATE TABLE IF NOT EXISTS memories(id INTEGER "
            "PRIMARY KEY, content TEXT NOT NULL);\n"
            "            CREATE VIRTUAL TABLE IF NOT EXISTS memory_search "
            "USING fts5(content, content=memories, content_rowid=id);\n"
            "            CREATE TRIGGER IF NOT EXISTS memories_ai AFTER "
            "INSERT ON memories BEGIN\n"
            "              INSERT INTO memory_search(rowid,content) "
            "VALUES(new.id,new.content); END;\n"
            "            CREATE TRIGGER IF NOT EXISTS memories_ad AFTER "
            "DELETE ON memories BEGIN\n"
            "              INSERT INTO memory_search(memory_search,rowid,conte"
            "nt) VALUES('delete',old.id,old.content); END;\n"
            "            CREATE TRIGGER IF NOT EXISTS memories_au AFTER "
            "UPDATE ON memories BEGIN\n"
            "              INSERT INTO memory_search(memory_search,rowid,conte"
            "nt) VALUES('delete',old.id,old.content);\n"
            "              INSERT INTO memory_search(rowid,content) "
            "VALUES(new.id,new.content); END;\n"
            "            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY "
            "KEY, value TEXT NOT NULL);\n"
            "            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY "
            "KEY, project TEXT NOT NULL, events TEXT NOT NULL);\n"
            "            CREATE TABLE IF NOT EXISTS recipes(id INTEGER "
            "PRIMARY KEY, name TEXT NOT NULL, steps TEXT NOT NULL,\n"
            "              schedule TEXT);\n"
            "            CREATE TABLE IF NOT EXISTS drafts(key TEXT PRIMARY "
            "KEY, text TEXT NOT NULL, conversation_id INTEGER\n"
            "              REFERENCES conversations(id) ON DELETE CASCADE, "
            "mode TEXT NOT NULL, updated_at TEXT NOT NULL);\n"
            "            CREATE TABLE IF NOT EXISTS phone_jobs(id TEXT "
            "PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,\n"
            "              digest TEXT NOT NULL, conversation_id INTEGER NOT "
            "NULL REFERENCES conversations(id) ON DELETE CASCADE,\n"
            "              message_id INTEGER NOT NULL UNIQUE REFERENCES "
            "messages(id) ON DELETE CASCADE,\n"
            "              state TEXT NOT NULL, mode TEXT NOT NULL, steps "
            "TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '',\n"
            "              updated_at TEXT NOT NULL);\n"
            "            CREATE INDEX IF NOT EXISTS phone_jobs_conversation "
            "ON phone_jobs(conversation_id);\n"
            "            CREATE TABLE IF NOT EXISTS "
            "deleted_requests(request_id TEXT PRIMARY KEY);\n"
            "        "
        )
        if "message_search" not in existing_tables:
            self.db.execute("INSERT INTO message_search(message_search) VALUES('rebuild')")
        if "memory_search" not in existing_tables:
            self.db.execute("INSERT INTO memory_search(memory_search) VALUES('rebuild')")
        self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.db.commit()
        self.recover_interrupted()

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
            with suppress(ValueError, TypeError):
                values[row["key"]] = json.loads(row["value"])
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
        if (job_id is None) == (request_id is None):
            raise ValueError("Choose one task identifier.")
        field, value = ("j.id", job_id) if job_id is not None else ("j.request_id", request_id)
        rows = self.rows(
            # The selected column is one of two literals; the row value stays parameterized.
            "SELECT j.*,m.content AS text FROM phone_jobs j JOIN messages m ON m.id=j.message_id WHERE "  # noqa: S608
            + field
            + "=?",
            (value,),
        )
        if not rows:
            return None
        result = rows[0]
        result["steps"] = json.loads(result["steps"])
        return result

    def accept_phone_job(
        self, request_id: str, digest: str, job_id: str, prompt: str, conversation_id: int | None, mode: str
    ) -> tuple[dict, bool]:
        """Atomically record admission, request deduplication and both message rows."""
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM deleted_requests WHERE request_id=?", (request_id,)).fetchone():
                raise ValueError(
                    "This request belonged to a deleted conversation. Start a new request instead."
                )
            previous = self.phone_job(request_id=request_id)
            if previous:
                if previous["digest"] != digest:
                    raise ValueError("This request identifier was already used for a different message.")
                return previous, False
            if conversation_id is None:
                cursor = self.db.execute("INSERT INTO conversations(title) VALUES(?)", (prompt[:100],))
                conversation_id = cursor.lastrowid
                assert conversation_id is not None  # noqa: S101 -- SQLite transaction invariant.
                self._initialize_answer_preferences(conversation_id)
            elif not self.db.execute(
                "SELECT id FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone():
                raise LookupError("This conversation was not found.")
            self._name_empty_conversation(conversation_id, prompt)
            self.db.execute(
                "INSERT INTO messages(conversation_id,role,content,status) VALUES(?,?,?,?)",
                (conversation_id, "user", prompt, "finished"),
            )
            response = self.db.execute(
                "INSERT INTO messages(conversation_id,role,content,status) VALUES(?,?,?,?)",
                (conversation_id, "assistant", "", "working"),
            )
            self.db.execute(
                (
                    "INSERT INTO phone_jobs(id,request_id,digest,conversation_id,messa"
                    "ge_id,state,mode,updated_at) VALUES(?,?,?,?,?,'working',?,?)"
                ),
                (job_id, request_id, digest, conversation_id, response.lastrowid, mode, self._now()),
            )
            result = self.phone_job(job_id=job_id)
            assert result is not None  # noqa: S101 -- SQLite transaction invariant.
            return result, True

    def checkpoint_phone_job(
        self, job_id: str, text: str, steps: list[dict], *, state: str = "working", error: str = ""
    ) -> None:
        if state not in {"working", "finished", "stopped", "failed"}:
            raise ValueError("Unsupported phone task state.")
        with self.lock, self.db:
            row = self.db.execute("SELECT message_id,state FROM phone_jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise LookupError("This phone task no longer exists.")
            if row["state"] != "working":
                return
            self.db.execute(
                "UPDATE messages SET content=?,status=? WHERE id=?", (text, state, row["message_id"])
            )
            self.db.execute(
                "UPDATE phone_jobs SET state=?,steps=?,error=?,updated_at=? WHERE id=?",
                (state, json.dumps(steps), error, self._now(), job_id),
            )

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

    def backup(self, destination: Path, *, validate: bool = True) -> Path:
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

    def auto_backup(self, keep: int = 7) -> Path:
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

    def restore(self, source: Path) -> Path:
        """Caller must pause phone access and finish all tasks before restoring."""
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
                    closing(
                        sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)
                    ) as database,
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

    def export_conversations(self, destination: Path, format: str = "json") -> Path:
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
                        lines.extend(
                            [f"### {message['role']} · {message['status']}", "", message["content"], ""]
                        )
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
