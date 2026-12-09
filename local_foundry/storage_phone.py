"""Atomic phone-task admission, deduplication and durable checkpoints."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_foundry.storage import Store


def phone_job(self: Store, *, job_id: str | None = None, request_id: str | None = None) -> dict | None:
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
    self: Store,
    request_id: str,
    digest: str,
    job_id: str,
    prompt: str,
    conversation_id: int | None,
    mode: str,
) -> tuple[dict, bool]:
    """Atomically record admission, request deduplication and both message rows."""
    with self.lock, self.db:
        self.db.execute("BEGIN IMMEDIATE")
        if self.db.execute("SELECT 1 FROM deleted_requests WHERE request_id=?", (request_id,)).fetchone():
            raise ValueError("This request belonged to a deleted conversation. Start a new request instead.")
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
        elif not self.db.execute("SELECT id FROM conversations WHERE id=?", (conversation_id,)).fetchone():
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
    self: Store, job_id: str, text: str, steps: list[dict], *, state: str = "working", error: str = ""
) -> None:
    if state not in {"working", "finished", "stopped", "failed"}:
        raise ValueError("Unsupported phone task state.")
    with self.lock, self.db:
        row = self.db.execute("SELECT message_id,state FROM phone_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise LookupError("This phone task no longer exists.")
        if row["state"] != "working":
            return
        self.db.execute("UPDATE messages SET content=?,status=? WHERE id=?", (text, state, row["message_id"]))
        self.db.execute(
            "UPDATE phone_jobs SET state=?,steps=?,error=?,updated_at=? WHERE id=?",
            (state, json.dumps(steps), error, self._now(), job_id),
        )
