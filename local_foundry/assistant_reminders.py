"""Durable desktop reminder cards and Activity inbox in the local profile.

The inbox is the delivery record. A tray alert is a best-effort hint after
commit, so a crash cannot replay an already delivered occurrence.
"""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_foundry.assistant_context import clear_assistant_draft
from local_foundry.assistant_schedule import Schedule, next_occurrence, utc_instant
from local_foundry.storage import Store

_GRACE = timedelta(minutes=1)
_DUE = "SELECT * FROM assistant_reminders WHERE status='active' AND due_at<=? ORDER BY due_at,id"


@dataclass(frozen=True)
class Reminder:
    id: int
    schedule: Schedule
    status: str
    created_at: datetime
    request: str


@dataclass(frozen=True)
class Delivery:
    reminder_id: int
    title: str
    due_at: datetime
    timezone: str
    delivered_at: datetime
    missed: bool


def _stamp(instant: datetime) -> str:
    # ISO strings only compare chronologically with one offset and precision.
    return utc_instant(instant).isoformat(timespec="microseconds")


def _fields(schedule: Schedule, now: datetime) -> tuple[str, str, str, str]:
    due = _stamp(schedule.due_at)
    if due <= _stamp(now):
        raise ValueError("Choose a reminder time in the future.")
    return schedule.title, due, schedule.timezone, schedule.recurrence


def _reminder(row: sqlite3.Row | None) -> Reminder:
    if row is None:
        raise ValueError("That reminder is no longer active.")
    schedule = Schedule(
        row["title"], datetime.fromisoformat(row["due_at"]), row["timezone"], row["recurrence"]
    )
    return Reminder(
        row["id"], schedule, row["status"], datetime.fromisoformat(row["created_at"]), row["request"]
    )


def _delivery(row: sqlite3.Row) -> Delivery:
    return Delivery(
        row["reminder_id"],
        row["title"],
        datetime.fromisoformat(row["due_at"]),
        row["timezone"],
        datetime.fromisoformat(row["delivered_at"]),
        bool(row["missed"]),
    )


class ReminderStore:
    def __init__(self, store: Store) -> None:
        self._store = store
        # Additive tables participate in SQLite backups, but have no link to
        # ordinary chat history, phone requests, memories or recipe execution.
        with store.lock, store.db as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """CREATE TABLE IF NOT EXISTS assistant_reminders(
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    recurrence TEXT NOT NULL CHECK(recurrence IN ('once','daily','weekdays','weekly')),
                    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','delivered','cancelled')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    request TEXT NOT NULL
                )"""
            )
            db.execute("CREATE INDEX IF NOT EXISTS assistant_due ON assistant_reminders(status,due_at)")
            db.execute(
                """CREATE TABLE IF NOT EXISTS assistant_deliveries(
                    reminder_id INTEGER NOT NULL REFERENCES assistant_reminders(id),
                    title TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    delivered_at TEXT NOT NULL,
                    missed INTEGER NOT NULL CHECK(missed IN (0,1)),
                    PRIMARY KEY(reminder_id,due_at)
                )"""
            )

    def create(
        self, schedule: Schedule, now: datetime, request: str = "", *, clear_draft: bool = False
    ) -> Reminder:
        stamp = _stamp(now)
        with self._store.lock, self._store.db as db:
            row = db.execute(
                "INSERT INTO assistant_reminders "
                "(title,due_at,timezone,recurrence,created_at,updated_at,request) "
                "VALUES(?,?,?,?,?,?,?) RETURNING *",
                (*_fields(schedule, now), stamp, stamp, request),
            ).fetchone()
            if clear_draft:
                clear_assistant_draft(db)
            return _reminder(row)

    def edit(self, reminder_id: int, schedule: Schedule, now: datetime) -> Reminder:
        with self._store.lock, self._store.db as db:
            row = db.execute(
                "UPDATE assistant_reminders SET title=?,due_at=?,timezone=?,recurrence=?,updated_at=? "
                "WHERE id=? AND status='active' RETURNING *",
                (*_fields(schedule, now), _stamp(now), reminder_id),
            ).fetchone()
            reminder = _reminder(row)
            # A clock rollback must not let an edit replay past occurrences.
            if db.execute(
                "SELECT 1 FROM assistant_deliveries WHERE reminder_id=? AND due_at>=?",
                (reminder_id, _stamp(schedule.due_at)),
            ).fetchone():
                raise ValueError("Choose a time after the last delivered reminder.")
            return reminder

    def cancel(self, reminder_id: int, now: datetime) -> Reminder:
        with self._store.lock, self._store.db as db:
            row = db.execute(
                "UPDATE assistant_reminders SET status='cancelled',updated_at=? "
                "WHERE id=? AND status='active' RETURNING *",
                (_stamp(now), reminder_id),
            ).fetchone()
            return _reminder(row)

    def reminders(self) -> list[Reminder]:
        with self._store.lock:
            rows = self._store.db.execute("SELECT * FROM assistant_reminders ORDER BY created_at,id")
            return [_reminder(row) for row in rows]

    def history(self) -> list[Delivery]:
        with self._store.lock:
            rows = self._store.db.execute(
                "SELECT * FROM assistant_deliveries ORDER BY delivered_at DESC,due_at DESC,reminder_id DESC"
            )
            return [_delivery(row) for row in rows]

    def deliver_due(self, now: datetime) -> list[Delivery]:
        """Commit one inbox item per due reminder, coalescing missed recurrences."""
        stamp = _stamp(now)
        with self._store.lock, self._store.db as db:
            # Keep idle ticks read-only. Recheck after acquiring the database
            # write lock in case another connection just delivered or cancelled.
            if db.execute(_DUE + " LIMIT 1", (stamp,)).fetchone() is None:
                return []
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(_DUE, (stamp,)).fetchall()
            return [_record(db, row, now.astimezone(UTC)) for row in rows]


def _record(db: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> Delivery:
    item = _reminder(row)
    schedule = item.schedule
    following = next_occurrence(schedule, now)
    missed = now - schedule.due_at > _GRACE
    stamp = _stamp(now)
    delivery = db.execute(
        "INSERT INTO assistant_deliveries(reminder_id,title,due_at,timezone,delivered_at,missed) "
        "VALUES(?,?,?,?,?,?) RETURNING *",
        (item.id, schedule.title, row["due_at"], schedule.timezone, stamp, missed),
    ).fetchone()
    if following is None:
        db.execute(
            "UPDATE assistant_reminders SET status='delivered',updated_at=? WHERE id=?", (stamp, item.id)
        )
    else:
        db.execute(
            "UPDATE assistant_reminders SET due_at=?,updated_at=? WHERE id=?",
            (_stamp(following), stamp, item.id),
        )
    return _delivery(delivery)
