"""Deterministic command, zone and calendar behavior, independent of the PC clock."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from local_foundry.assistant_intent import parse_reminder
from local_foundry.assistant_schedule import MAX_TITLE, Schedule, local_due, next_occurrence

INDIA = "Asia/Kolkata"
NEW_YORK = "America/New_York"
NOW = datetime(2026, 12, 15, 8, 30, tzinfo=UTC)  # Tuesday, 14:00 in India


@pytest.mark.parametrize(
    ("request_text", "title", "instant", "repeat"),
    [
        ("Remind me in 10 minutes to stretch", "stretch", "2026-12-15T08:40", "once"),
        ("Remind me to call Sam tomorrow at 6pm", "call Sam", "2026-12-16T12:30", "once"),
        ("Remind me every Monday at 9am to review notes", "review notes", "2026-12-21T03:30", "weekly"),
        ("Remind me to stretch weekdays at 14:30.", "stretch", "2026-12-15T09:00", "weekdays"),
        ("Remind me to stretch at 2 PM every day", "stretch", "2026-12-16T08:30", "daily"),
        (
            "Remind me weekly on Friday at 11:30 to plan next steps",
            "plan next steps",
            "2026-12-18T06:00",
            "weekly",
        ),
        ("Set a reminder for 5pm for my meeting", "my meeting", "2026-12-15T11:30", "once"),
        ("Remind   me   to call May tomorrow at noon", "call May", "2026-12-16T06:30", "once"),
        ("Remind me to call AJ at 5:45 PM tomorrow", "call AJ", "2026-12-16T12:15", "once"),
        ("Remind me to play chess on Tuesday at noon", "play chess", "2026-12-22T06:30", "once"),
        ("Remind me every Tuesday at 12am to test", "test", "2026-12-21T18:30", "weekly"),
        ("Remind me to reflect at midnight", "reflect", "2026-12-15T18:30", "once"),
        ("Set a reminder for tomorrow at 12 PM to test", "test", "2026-12-16T06:30", "once"),
        ("Please add a reminder daily at 20:00 to draw", "draw", "2026-12-15T14:30", "daily"),
        ("Can you please remind me to stretch in 1h?", "stretch", "2026-12-15T09:30", "once"),
        ("Would you remind me in 15 secs to check?", "check", "2026-12-15T08:30:15", "once"),
        ("Remind me to read on 2028-02-29 at 9:30am", "read", "2028-02-29T04:00", "once"),
        ("REMIND ME TODAY AT 15:00, ABOUT Tea", "Tea", "2026-12-15T09:30", "once"),
        ("Remind me to walk in 1 week", "walk", "2026-12-22T08:30", "once"),
        ("Remind me to take a break at 3pm", "take a break", "2026-12-15T09:30", "once"),
    ],
)
def test_explicit_request(request_text: str, title: str, instant: str, repeat: str) -> None:
    result = parse_reminder(request_text, NOW, INDIA)
    assert result == Schedule(title, datetime.fromisoformat(instant).replace(tzinfo=UTC), INDIA, repeat)


def test_explicit_zone_controls_calendar_even_if_local_day_differs() -> None:
    requested = "Remind me to call Sam on 2027-03-10 at 17:00 Europe/London"
    assert parse_reminder(requested, NOW, INDIA) == Schedule(
        "call Sam", datetime(2027, 3, 10, 17, tzinfo=UTC), "Europe/London", "once"
    )
    now = datetime(2026, 12, 31, 23, tzinfo=UTC)
    assert parse_reminder("Remind me tomorrow at noon in Asia/Kolkata to call", now, NEW_YORK) == Schedule(
        "call", datetime(2027, 1, 2, 6, 30, tzinfo=UTC), INDIA, "once"
    )
    assert parse_reminder("Remind me to check at 09:00 utc", NOW, INDIA) == Schedule(
        "check", NOW + timedelta(minutes=30), "UTC", "once"
    )


@pytest.mark.parametrize("days", [3, 4, 5])
def test_first_weekday_after_friday_afternoon_or_weekend_is_monday(days: int) -> None:
    result = parse_reminder("Remind me every weekday at 10am to read", NOW + timedelta(days=days), INDIA)
    assert result == Schedule("read", datetime(2026, 12, 21, 4, 30, tzinfo=UTC), INDIA, "weekdays")


@pytest.mark.parametrize(
    "text",
    [
        "Hello",
        "How can I set a reminder?",
        "Explain “remind me in 2 hours to rest”",
        "Do not remind me to go tomorrow at noon",
        "Remind me what we discussed yesterday",
        "Can you remind me how a widget works?",
        "Remind me of the formula for acceleration",
        "Cancel my reminder",
    ],
)
def test_ordinary_chat_never_creates_a_schedule(text: str) -> None:
    assert parse_reminder(text, NOW, INDIA) is None


@pytest.mark.parametrize(
    "body",
    [
        "",
        "to stretch",
        "to stretch at 5",
        "to stretch after work",
        "to stretch at 1pm today",
        "to stretch at 20:80",
        "to stretch at 15pm",
        "to stretch at 9am PST",
        "to stretch at 9am Earth/Fiction",
        "to stretch 2026-02-29 at 9am",
        "to stretch 2026-01-01 at 9am",
        "to stretch in 0 seconds",
        "to stretch in 99999999 weeks",
        "in ten minutes to stretch",
        "to stretch at 9am and at 4pm",
        "to stretch every month at 9am",
        "to stretch on 03/04 at 9am",
        "to stretch on March 4 at 9am",
        "to stretch on the 3rd at 9am",
        "to stretch on Thu at 9am",
        "to stretch next Saturday at 9am",
        "to stretch at 9am\nto read at 4pm",
        "to " + "x" * 700 + " at 9am",
        "to " + "x" * (MAX_TITLE + 1) + " at 9am",
    ],
)
def test_unclear_unsupported_or_past_request_requires_clarification(body: str) -> None:
    with pytest.raises(ValueError):
        parse_reminder("Remind me " + body, NOW, INDIA)


def test_duration_and_calendar_day_differ_across_spring_clock_change() -> None:
    noon = datetime(2026, 3, 7, 17, tzinfo=UTC)
    assert parse_reminder("Remind me in 24 hours to stretch", noon, NEW_YORK) == Schedule(
        "stretch", noon + timedelta(hours=24), NEW_YORK, "once"
    )
    assert parse_reminder("Remind me in 1 day to stretch", noon, NEW_YORK) == Schedule(
        "stretch", noon + timedelta(hours=23), NEW_YORK, "once"
    )


def test_initial_clock_gap_or_fold_requires_an_unambiguous_choice() -> None:
    with pytest.raises(ValueError, match="does not exist"):
        local_due(datetime(2026, 3, 8, 2, 30), NEW_YORK)
    with pytest.raises(ValueError, match="twice"):
        local_due(datetime(2026, 11, 1, 1, 30), NEW_YORK)
    with pytest.raises(ValueError, match="without an offset"):
        local_due(NOW, NEW_YORK)
    with pytest.raises(ValueError, match="calendar range"):
        local_due(datetime.min, "Etc/GMT-12")


def test_repeating_gap_skips_missing_week_without_permanent_clock_shift() -> None:
    weekly = Schedule("water plants", datetime(2026, 3, 1, 7, 30, tzinfo=UTC), NEW_YORK, "weekly")
    assert next_occurrence(weekly, weekly.due_at) == datetime(2026, 3, 15, 6, 30, tzinfo=UTC)


def test_fall_clock_change_does_not_repeat_the_same_local_hour() -> None:
    daily = Schedule("read", datetime(2026, 10, 31, 5, 30, tzinfo=UTC), NEW_YORK, "daily")
    first_fold = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert next_occurrence(daily, daily.due_at) == first_fold
    assert next_occurrence(daily, first_fold) == datetime(2026, 11, 2, 6, 30, tzinfo=UTC)


def test_normalize_aware_input_and_never_replay_a_one_shot() -> None:
    instant = NOW.astimezone(timezone(timedelta(hours=3)))
    once = Schedule(" read ", instant, INDIA, "once")
    assert once.title == "read"
    assert once.due_at.tzinfo is UTC
    assert next_occurrence(once, NOW - timedelta(seconds=1)) == NOW
    assert next_occurrence(once, NOW) is None
    assert next_occurrence(once, NOW + timedelta(days=9000)) is None
    assert next_occurrence(Schedule("read", NOW, "UTC", "daily"), datetime.max.replace(tzinfo=UTC)) is None


def test_weekday_recurrence_skips_backlog_and_weekend() -> None:
    weekday = Schedule("read", NOW, INDIA, "weekdays")
    friday = datetime(2030, 1, 4, 19, tzinfo=UTC)
    assert next_occurrence(weekday, friday) == datetime(2030, 1, 7, 8, 30, tzinfo=UTC)
    assert next_occurrence(weekday, friday - timedelta(hours=12)) == friday.replace(hour=8, minute=30)


def test_schedule_rejects_invalid_fields() -> None:
    with pytest.raises(ValueError, match="one-line"):
        Schedule("  ", NOW, INDIA, "daily")
    with pytest.raises(ValueError, match="time zone"):
        Schedule("read", NOW.replace(tzinfo=None), INDIA, "daily")
    with pytest.raises(ValueError, match="time zone"):
        Schedule("read", NOW, "C:/invalid", "daily")
    with pytest.raises(ValueError, match="daily"):
        Schedule("read", NOW, INDIA, "monthly")
    with pytest.raises(ValueError, match="Monday"):
        Schedule("read", NOW + timedelta(days=4), INDIA, "weekdays")
