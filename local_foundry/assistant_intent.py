"""Parse explicit reminder commands locally. Model text never enters the action path."""

import re
from datetime import date, datetime, time, timedelta

from local_foundry.assistant_schedule import WEEKDAYS, Schedule, local_due, reminder_zone, utc_instant

_MAX_COMMAND = 512
_MAX_DELAY = timedelta(days=366)
_HALF_DAY = 12
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY_NAME = "|".join(_DAYS)
_DATE = (
    rf"(?:today|tomorrow|(?:on )?(?:[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}|{_DAY_NAME})"
    rf"|weekdays|every weekday|daily|every day|(?:every|weekly on) (?:{_DAY_NAME}))"
)
_CLOCK = r"(?:noon|midnight|[0-9]{1,2}(?::[0-9]{2})? ?[ap]m|[0-9]{1,2}:[0-9]{2})"
_COMMAND = re.compile(
    r"^(?:please )?(?:(?:can|could|will|would) you (?:please )?)?"
    r"(?:remind me|(?:set|add|create|schedule) (?:me )?(?:a )?reminder)\b",
    re.IGNORECASE,
)
_RECALL = re.compile(r"^(?:what|how|when|why|who|where|which|if|of)\b", re.IGNORECASE)
_WHEN = re.compile(
    rf"(?:(?P<day>{_DATE}) (?:at )?(?P<clock>{_CLOCK})"
    rf"|(?:at )?(?P<time>{_CLOCK})(?: (?P<date>{_DATE}))?"
    r"|in (?P<amount>[0-9]{1,8}) ?(?P<unit>seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w))"
    r"(?:(?: in)? (?P<zone>UTC|[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+){1,2}))?",
    re.IGNORECASE,
)
# Reject leftover time hints rather than accidentally scheduling "next month at 9am" today.
_EXTRA_TIME = re.compile(
    rf"\b(?:{_DATE}|{_CLOCK}|mon|tue|wed|thu|fri|sat|sun|every(?:day)?|tonight|weekly|monthly|yearly|"
    r"annually|morning|afternoon|evening|night|weekend|next(?:$| (?:day|week|month|year))|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?) [0-9]+\w*|"
    r"(?:at|on|in|after) (?:the )?[0-9]+\w*|[0-9]+[/.-][0-9]+|remind me)\b",
    re.IGNORECASE,
)
_HELP = (
    "Include one task and a clear time. Try “Remind me in 10 minutes to stretch” "
    "or “Remind me to call Sam tomorrow at 6pm”."
)


def _parts(request: str) -> tuple[str, re.Match[str]]:
    """Accept time first or task first, with the entire time phrase accounted for."""
    request = re.sub("^for ", "", request, flags=re.IGNORECASE)
    leading = re.match("(?:to|about) ", request, re.IGNORECASE)
    if leading:
        for space in re.finditer(" ", request):
            if space.start() > leading.end() and (when := _WHEN.fullmatch(request, space.end())):
                return request[leading.end() : space.start()].removesuffix(","), when
    else:
        for marker in re.finditer(" (?:to|about|for) ", request, re.IGNORECASE):
            if when := _WHEN.fullmatch(request[: marker.start()].removesuffix(",")):
                return request[marker.end() :], when
    raise ValueError(_HELP)


def _clock(value: str) -> time:
    value = value.lower().replace(" ", "")
    if value in ("noon", "midnight"):
        return time(_HALF_DAY if value == "noon" else 0)
    clock = value.removesuffix("am").removesuffix("pm")
    hour_part, _, minute_part = clock.partition(":")
    hour = int(hour_part)
    if clock != value:
        if not 1 <= hour <= _HALF_DAY:
            raise ValueError("Use an hour from 1 to 12 with AM or PM.")
        hour = hour % _HALF_DAY + (_HALF_DAY if value.endswith("pm") else 0)
    try:
        return time(hour, int(minute_part or 0))
    except ValueError as error:
        raise ValueError("Use a valid time such as 9:30am or 21:30.") from error


def _calendar_day(value: str, today: date) -> tuple[date, str, int]:
    """Return day, recurrence and number of days to advance if today's time passed."""
    value = value.lower().removeprefix("on ")
    if not value:
        return today, "once", 1
    if value in ("today", "tomorrow"):
        return today + timedelta(days=int(value == "tomorrow")), "once", 0
    if value in ("daily", "every day"):
        return today, "daily", 1
    if value in ("weekdays", "every weekday"):
        return today, "weekdays", 1
    day = value.removeprefix("every ").removeprefix("weekly on ")
    if day in _DAYS:
        offset = (_DAYS.index(day) - today.weekday()) % len(_DAYS)
        return today + timedelta(days=offset), "once" if day == value else "weekly", len(_DAYS)
    try:
        return date.fromisoformat(value), "once", 0
    except ValueError as error:
        raise ValueError("Use a valid calendar date in YYYY-MM-DD format.") from error


def _calendar_time(when: re.Match[str], now: datetime, zone: str) -> tuple[datetime, str]:
    local = now.astimezone(reminder_zone(zone)).replace(tzinfo=None)
    day, recurrence, advance = _calendar_day(when["day"] or when["date"] or "", local.date())
    clock = _clock(when["clock"] or when["time"])
    if datetime.combine(day, clock) <= local:
        day += timedelta(days=advance)
    while recurrence == "weekdays" and day.weekday() >= WEEKDAYS:
        day += timedelta(days=1)
    due = local_due(datetime.combine(day, clock), zone)
    if due <= now:
        raise ValueError("That time has passed. Choose a future date and time.")
    return due, recurrence


def _delay(when: re.Match[str], now: datetime, zone: str) -> datetime:
    unit = when["unit"][0].lower()
    seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    delay = timedelta(seconds=int(when["amount"]) * seconds[unit])
    if not timedelta(0) < delay <= _MAX_DELAY:
        raise ValueError("Use a delay from one second to 366 days, or give a specific date and time.")
    if unit in ("d", "w"):
        local = now.astimezone(reminder_zone(zone)).replace(tzinfo=None)
        return local_due(local + delay, zone)
    return now + delay


def parse_reminder(text: str, now: datetime, timezone: str) -> Schedule | None:
    """Return None for chat, or ask for clarification with ValueError before any write."""
    command = re.sub(" +", " ", text.strip())
    prefix = _COMMAND.match(command)
    if not prefix:
        return None
    request = command[prefix.end() :].strip().rstrip("?.!")
    if _RECALL.match(request):
        return None
    if len(command) > _MAX_COMMAND or not command.isprintable():
        raise ValueError("Send one short reminder at a time on a single line.")
    title, when = _parts(" ".join(request.split()))
    if _EXTRA_TIME.search(title):
        raise ValueError(_HELP)
    zone = when["zone"] or timezone
    if zone.lower() == "utc":
        zone = "UTC"
    now = utc_instant(now)
    if when["amount"]:
        return Schedule(title, _delay(when, now, zone), zone, "once")
    due, recurrence = _calendar_time(when, now, zone)
    return Schedule(title, due, zone, recurrence)
