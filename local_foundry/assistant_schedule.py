"""Reminders use UTC instants for storage and local wall times for calendar repeats."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_TITLE = 240
WEEKDAYS = 5
RECURRENCES = ("once", "daily", "weekdays", "weekly")


def reminder_zone(timezone: str) -> ZoneInfo:
    # A user-entered zone must be an IANA key, never a drive or filesystem path.
    if not timezone or ":" in timezone or "\\" in timezone:
        raise ValueError("Choose a time zone such as Asia/Kolkata or Europe/London.")
    try:
        return ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError, OSError) as error:
        raise ValueError("Choose a time zone such as Asia/Kolkata or Europe/London.") from error


def utc_instant(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("An exact time with a time zone is required.")
    return value.astimezone(UTC)


@dataclass(frozen=True)
class Schedule:
    title: str
    due_at: datetime
    timezone: str
    recurrence: str

    def __post_init__(self) -> None:
        if not self.title.strip() or len(self.title) > MAX_TITLE or not self.title.isprintable():
            raise ValueError(f"Use a one-line reminder of 1 to {MAX_TITLE} characters.")
        if self.recurrence not in RECURRENCES:
            raise ValueError("Choose once, daily, weekdays or weekly.")
        instant = utc_instant(self.due_at)
        local = instant.astimezone(reminder_zone(self.timezone))
        if self.recurrence == "weekdays" and local.weekday() >= WEEKDAYS:
            raise ValueError("Choose a Monday through Friday for a weekday reminder.")
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "due_at", instant)


def _first_instant(naive: datetime, zone: ZoneInfo) -> datetime | None:
    """A nonexistent time does not survive a local to UTC to local round trip."""
    first = naive.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if first.astimezone(zone).replace(tzinfo=None) != naive:
        return None
    return first


def local_due(naive: datetime, timezone: str) -> datetime:
    """Require a unique instant when the user picks a date and time."""
    if naive.tzinfo is not None:
        raise ValueError("Choose a local date and time without an offset.")
    zone = reminder_zone(timezone)
    try:
        first = _first_instant(naive, zone)
        second = naive.replace(tzinfo=zone, fold=1).astimezone(UTC)
    except OverflowError as error:
        raise ValueError("Choose a date within the calendar range.") from error
    if first is None:
        raise ValueError("That local time does not exist when the clocks change. Choose another time.")
    if first != second:
        raise ValueError("That local time occurs twice when the clocks change. Choose another time.")
    return first


def next_occurrence(schedule: Schedule, after: datetime) -> datetime | None:
    """Skip missed repeats in constant time. Skip gaps and fire only once during a fold."""
    after = utc_instant(after)
    if schedule.due_at > after:
        return schedule.due_at
    if schedule.recurrence == "once":
        return None
    zone = reminder_zone(schedule.timezone)
    anchor = schedule.due_at.astimezone(zone)
    start = after.astimezone(zone).date()
    # Even a weekly reminder across a skipped local day needs at most two weeks.
    for offset in range(15):
        try:
            day = start + timedelta(days=offset)
            if schedule.recurrence == "weekdays" and day.weekday() >= WEEKDAYS:
                continue
            if schedule.recurrence == "weekly" and day.weekday() != anchor.weekday():
                continue
            candidate = _first_instant(datetime.combine(day, anchor.time()), zone)
        except OverflowError:
            return None
        if candidate is not None and candidate > after:
            return candidate
    return None
