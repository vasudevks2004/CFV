import json
import sqlite3
import threading
from pathlib import Path

from local_foundry.security import Approvals


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, title TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL
              REFERENCES conversations(id), role TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL);
            CREATE VIRTUAL TABLE IF NOT EXISTS message_search USING fts5(content, content=messages, content_rowid=id);
            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
              INSERT INTO message_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
              INSERT INTO message_search(message_search,rowid,content) VALUES('delete',old.id,old.content); END;
            CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT NOT NULL);
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_search USING fts5(content, content=memories, content_rowid=id);
            CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
              INSERT INTO memory_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
              INSERT INTO memory_search(memory_search,rowid,content) VALUES('delete',old.id,old.content); END;
            CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
              INSERT INTO memory_search(memory_search,rowid,content) VALUES('delete',old.id,old.content);
              INSERT INTO memory_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, project TEXT NOT NULL, events TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS recipes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, steps TEXT NOT NULL,
              schedule TEXT);
        """)
        self.db.commit()

    def execute(self, sql: str, args: tuple = ()) -> int:
        with self.lock, self.db:
            cursor = self.db.execute(sql, args)
            return cursor.lastrowid or 0

    def rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, args)]

    def conversation(self, title: str = "New conversation") -> int:
        return self.execute("INSERT INTO conversations(title) VALUES(?)", (title[:100],))

    def message(self, conversation: int, role: str, content: str, status: str = "finished") -> None:
        self.execute("INSERT INTO messages(conversation_id,role,content,status) VALUES(?,?,?,?)",
                     (conversation, role, content, status))

    def messages(self, conversation: int) -> list[dict]:
        return self.rows("SELECT role,content,status FROM messages WHERE conversation_id=? ORDER BY id", (conversation,))

    def delete_conversation(self, conversation: int) -> bool:
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation,)).fetchone() is None:
                return False
            self.db.execute("DELETE FROM messages WHERE conversation_id=?", (conversation,))
            self.db.execute("DELETE FROM conversations WHERE id=?", (conversation,))
            return True

    def setting(self, key: str, default=None):
        rows = self.rows("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, key: str, value) -> None:
        self.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value)))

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
