"""Saved recipes schedule a local notification; each execution is a deliberate UI action."""

import json
from collections.abc import Callable

from apscheduler.schedulers.background import BackgroundScheduler
from jsonschema import Draft202012Validator

from local_foundry.storage import Store
from local_foundry.tools import STRING, object_schema

MAX_SCHEDULE_INTERVAL_MINUTES = 525600

RECIPE_SCHEMA = {
    "type": "array",
    "minItems": 1,
    "maxItems": 12,
    "items": object_schema(
        {"action": {"enum": ["chat", "portfolio", "image"]}, "prompt": STRING}, ["action", "prompt"]
    ),
}


class Recipes:
    def __init__(self, store: Store, notify: Callable[[int], None]) -> None:
        self.store, self.notify = store, notify
        self.scheduler = BackgroundScheduler()

    def save(self, name: str, steps: list[dict], minutes: int | None = None) -> int:
        Draft202012Validator(RECIPE_SCHEMA).validate(steps)
        if minutes is not None and not 1 <= minutes <= MAX_SCHEDULE_INTERVAL_MINUTES:
            raise ValueError("Interval must be 1 minute to 1 year")
        recipe_id = self.store.execute(
            "INSERT INTO recipes(name,steps,schedule) VALUES(?,?,?)",
            (name[:100], json.dumps(steps), str(minutes) if minutes else None),
        )
        if minutes:
            self._schedule(recipe_id, minutes)
        return recipe_id

    def _schedule(self, recipe_id: int, minutes: int) -> None:
        self.scheduler.add_job(
            self.notify,
            "interval",
            minutes=minutes,
            args=[recipe_id],
            id=str(recipe_id),
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    def start(self) -> None:
        for row in self.store.rows("SELECT id,schedule FROM recipes WHERE schedule IS NOT NULL"):
            self._schedule(row["id"], int(row["schedule"]))
        self.scheduler.start()

    def close(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
