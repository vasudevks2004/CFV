"""Recipe persistence and scheduling decisions without Qt dependencies."""

import json
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from local_foundry.automation import Recipes
from local_foundry.storage import Store


@dataclass(frozen=True)
class DueRecipe:
    action: Literal["run", "skipped", "notify"]
    steps: list[dict] = field(default_factory=list)


class RecipeController:
    def __init__(self, store: Store, recipes: Recipes, *, clock: Callable[[], int] | None = None) -> None:
        self.store, self.recipes, self.clock = store, recipes, clock

    def rows(self) -> list[dict]:
        return self.store.rows("SELECT * FROM recipes ORDER BY id DESC")

    def save(
        self,
        name: str,
        editor: str | Callable[[], str],
        minutes: int | Callable[[], int],
        automatic: bool | Callable[[], bool],
    ) -> int:
        title = name or "Local recipe"
        source = editor() if callable(editor) else editor
        steps = json.loads(source)
        interval = minutes() if callable(minutes) else minutes
        identifier = self.recipes.save(title, steps, interval or None)
        enabled = automatic() if callable(automatic) else automatic
        self.store.set_setting(f"recipe_auto_{identifier}", enabled)
        return identifier

    def due(self, identifier: int, blocked: Callable[[], bool]) -> DueRecipe:
        if self.store.setting(f"recipe_auto_{identifier}", False):
            if blocked():
                return DueRecipe("skipped")
            rows = self.store.rows("SELECT steps FROM recipes WHERE id=?", (identifier,))
            if rows:
                return DueRecipe("run", json.loads(rows[0]["steps"]))
        return DueRecipe("notify")

    @staticmethod
    def parse_steps(source: str) -> deque[dict]:
        return deque(json.loads(source))

    @staticmethod
    def next_step(steps: deque[dict]) -> dict | None:
        return steps.popleft() if steps else None

    @staticmethod
    def mode_for(step: dict) -> str:
        return "Build portfolio" if step["action"] == "portfolio" else "Chat"

    def project_name(self) -> str:
        instant = self.clock() if self.clock is not None else time.time_ns()
        return f"recipe-portfolio-{instant}"
