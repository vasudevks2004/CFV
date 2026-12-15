from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from sqlite3 import IntegrityError
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest

from local_foundry.assistant_context import AssistantContext
from local_foundry.assistant_reminders import Delivery, ReminderStore
from local_foundry.assistant_schedule import Schedule
from local_foundry.storage import Store

NOW = datetime(2027, 3, 12, 12, tzinfo=UTC)
DUE = NOW + timedelta(hours=2)
ONCE = Schedule("Review notes", DUE, "America/New_York", "once")
REQUEST = "Remind me in two hours to review notes"


def test_failed_send_keeps_draft_and_creates_no_card(tmp_path: Path) -> None:
    with closing(Store(tmp_path / "profile.sqlite3")) as store:
        context = AssistantContext(store)
        reminders = ReminderStore(store)
        context.set_draft(REQUEST)
        store.execute(
            "CREATE TEMP TRIGGER block_clear BEFORE DELETE ON assistant_draft "
            "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
        )
        with pytest.raises(IntegrityError, match="simulated failure"):
            reminders.create(ONCE, NOW, REQUEST, clear_draft=True)
        assert reminders.reminders() == []
        assert context.draft() == REQUEST
        store.execute("DROP TRIGGER block_clear")
        item = reminders.create(ONCE, NOW, REQUEST, clear_draft=True)
        assert context.draft() == ""
        assert reminders.reminders() == [item]
        assert context.messages() == []
        context.set_draft("Draft worked on before manual reminder")
        reminders.create(ONCE, NOW)
        assert context.draft() == "Draft worked on before manual reminder"


def test_previous_profile_restores_without_replaying_newer_data(tmp_path: Path) -> None:
    with closing(Store(tmp_path / "profile.sqlite3")) as store:
        legacy = store.backup(tmp_path / "legacy.sqlite3")
        reminders = ReminderStore(store)
        reminders.create(ONCE, NOW)
        delivered = reminders.deliver_due(DUE)
        safety = store.restore(legacy)
        restored = ReminderStore(store)
        assert restored.reminders() == []
        assert restored.history() == []
        store.restore(safety)
        recovered = ReminderStore(store)
        assert recovered.history() == delivered
        assert recovered.deliver_due(DUE) == []


def test_card_is_persistent_and_isolated_from_chat_and_memory(tmp_path: Path) -> None:
    path = tmp_path / "profile.sqlite3"
    with closing(Store(path)) as store:
        original = store.conversation("Sample")
        store.message(original, "user", "Sample message")
        store.save_draft("desktop:new", "Sample draft")
        store.set_setting("theme", "dark")
        version = store.schema_version
        reminders = ReminderStore(store)
        created = reminders.create(ONCE, NOW, REQUEST)
        assert created.status == "active"
        assert created.created_at == NOW
        assert created.request == REQUEST
        assert created.schedule == ONCE
        assert store.schema_version == version
        assert store.rows("SELECT * FROM memories") == []
        assert store.rows("SELECT * FROM recipes") == []
        assert store.rows("SELECT * FROM phone_jobs") == []
        exported = store.export_conversations(tmp_path / "export.json").read_text(encoding="utf-8")
        assert REQUEST not in exported
        assert "Sample message" in exported
        backup = store.backup(tmp_path / "copy.sqlite3")
    for profile in (path, backup):
        with closing(Store(profile)) as reopened:
            assert ReminderStore(reopened).reminders() == [created]
            assert reopened.setting("theme") == "dark"
            assert reopened.load_draft("desktop:new")["text"] == "Sample draft"


def test_edit_changes_schedule_and_cancel_survives_restart(tmp_path: Path) -> None:
    path = tmp_path / "profile.sqlite3"
    edited = Schedule("Alice's notes", DUE + timedelta(hours=1), "Asia/Kolkata", "weekly")
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        item = reminders.create(ONCE, NOW, REQUEST)
        updated = reminders.edit(item.id, edited, NOW + timedelta(minutes=5))
        assert updated.id == item.id
        assert updated.created_at == NOW
        assert updated.request == REQUEST
        assert updated.schedule == edited
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        assert reminders.reminders() == [updated]
        assert reminders.deliver_due(DUE) == []
        cancelled = reminders.cancel(item.id, DUE)
        assert cancelled.status == "cancelled"
        with pytest.raises(ValueError, match="no longer active"):
            reminders.edit(item.id, edited, DUE)
        with pytest.raises(ValueError, match="no longer active"):
            reminders.cancel(item.id, DUE)
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        assert reminders.reminders() == [cancelled]
        assert reminders.deliver_due(DUE + timedelta(days=10)) == []
        assert reminders.history() == []


def test_invalid_or_past_time_does_not_mutate_state(tmp_path: Path) -> None:
    with closing(Store(tmp_path / "profile.sqlite3")) as store:
        reminders = ReminderStore(store)
        with pytest.raises(ValueError, match="time zone"):
            reminders.create(ONCE, NOW.replace(tzinfo=None))
        with pytest.raises(ValueError, match="future"):
            reminders.create(ONCE, DUE)
        item = reminders.create(ONCE, NOW)
        with pytest.raises(ValueError, match="future"):
            reminders.edit(item.id, ONCE, DUE + timedelta(seconds=1))
        assert reminders.reminders() == [item]


@pytest.mark.parametrize(("late", "missed"), [(0, False), (60, False), (61, True), (86400, True)])
def test_once_delivers_at_the_instant_then_never_replays(tmp_path: Path, late: int, missed: bool) -> None:
    path = tmp_path / "profile.sqlite3"
    arrival = DUE + timedelta(seconds=late)
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        item = reminders.create(ONCE, NOW)
        assert reminders.deliver_due(DUE - timedelta(microseconds=1)) == []
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        event = Delivery(item.id, ONCE.title, DUE, ONCE.timezone, arrival, missed)
        assert reminders.deliver_due(arrival.astimezone(ZoneInfo("Asia/Kolkata"))) == [event]
        assert reminders.history() == [event]
        assert reminders.reminders()[0].status == "delivered"
        with pytest.raises(ValueError, match="no longer active"):
            reminders.cancel(item.id, arrival)
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        assert reminders.deliver_due(DUE) == []
        assert reminders.deliver_due(arrival + timedelta(days=1)) == []
        assert reminders.history() == [event]


@pytest.mark.parametrize(("repeat", "next_day"), [("daily", 16), ("weekdays", 16), ("weekly", 19)])
def test_restart_coalesces_missed_days_across_dst(tmp_path: Path, repeat: str, next_day: int) -> None:
    path = tmp_path / "profile.sqlite3"
    schedule = Schedule("Study", DUE, "America/New_York", repeat)
    with closing(Store(path)) as store:
        item = ReminderStore(store).create(schedule, NOW)
    resumed = datetime(2027, 3, 15, 14, tzinfo=UTC)
    next_due = datetime(2027, 3, next_day, 13, tzinfo=UTC)
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        missed = Delivery(item.id, "Study", DUE, schedule.timezone, resumed, True)
        assert reminders.deliver_due(resumed) == [missed]
        assert reminders.deliver_due(resumed) == []
        assert reminders.reminders()[0].schedule.due_at == next_due
        with pytest.raises(ValueError, match="last delivered"):
            reminders.edit(item.id, schedule, NOW)  # Simulate setting the system clock back.
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        assert reminders.deliver_due(resumed) == []
        on_time = Delivery(item.id, "Study", next_due, schedule.timezone, next_due, False)
        assert reminders.deliver_due(next_due) == [on_time]
        changed = Schedule("Another title", next_due + timedelta(hours=1), "UTC", "once")
        reminders.edit(item.id, changed, next_due)
        reminders.cancel(item.id, next_due)
        assert reminders.history() == [on_time, missed]


def test_two_connections_cannot_deliver_the_same_occurrence_twice(tmp_path: Path) -> None:
    path = tmp_path / "profile.sqlite3"
    with closing(Store(path)) as first, closing(Store(path)) as second:
        left, right = ReminderStore(first), ReminderStore(second)
        left.create(ONCE, NOW)
        left.create(Schedule("Daily", DUE, "UTC", "daily"), NOW)
        ready = Barrier(2)

        def tick(inbox: ReminderStore) -> list[Delivery]:
            ready.wait(timeout=10)
            return inbox.deliver_due(DUE)

        with ThreadPoolExecutor(max_workers=2) as pool:
            batches = list(pool.map(tick, [left, right]))
        assert sorted(map(len, batches)) == [0, 2]
        assert left.history() == right.history() == list(reversed(batches[0] + batches[1]))
        assert left.deliver_due(DUE) == []


def test_inbox_and_schedules_roll_back_together_if_delivery_fails(tmp_path: Path) -> None:
    path = tmp_path / "profile.sqlite3"
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        one = reminders.create(ONCE, NOW)
        two = reminders.create(Schedule("Daily", DUE, "UTC", "daily"), NOW)
        store.execute(
            "CREATE TEMP TRIGGER fail_advance BEFORE UPDATE ON assistant_reminders "
            "WHEN NEW.recurrence='daily' BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
        )
        with pytest.raises(IntegrityError, match="simulated failure"):
            reminders.deliver_due(DUE)
        assert reminders.history() == []
        assert reminders.reminders() == [one, two]
    with closing(Store(path)) as store:
        reminders = ReminderStore(store)
        assert [event.reminder_id for event in reminders.deliver_due(DUE)] == [one.id, two.id]
        assert reminders.deliver_due(DUE) == []
