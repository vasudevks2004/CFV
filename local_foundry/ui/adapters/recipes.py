"""Recipes widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import sqlite3
from collections import deque
from typing import TYPE_CHECKING

from jsonschema import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QListWidgetItem,
)

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def refresh_recipes(window: MainWindow) -> None:
    window.recipe_list.clear()
    for row in window.recipes_controller.rows():
        item = QListWidgetItem(row["name"] + (f" · every {row['schedule']} min" if row["schedule"] else ""))
        item.setData(Qt.ItemDataRole.UserRole, row)
        window.recipe_list.addItem(item)


def save_recipe(window: MainWindow) -> None:
    try:
        window.recipes_controller.save(
            window.recipe_name.text(),
            window.recipe_editor.toPlainText,
            window.recipe_minutes.value,
            window.auto_recipe.isChecked,
        )
        window.refresh_recipes()
    except (ValueError, ValidationError, sqlite3.Error, OSError) as exc:
        window.notify(str(exc))


def recipe_due(window: MainWindow, recipe_id: int) -> None:
    decision = window.recipes_controller.due(
        recipe_id,
        lambda: bool(window.is_busy() or window.recipe_steps or window.composer.toPlainText().strip()),
    )
    if decision.action == "skipped":
        window.logs.appendPlainText(
            f"Scheduled recipe #{recipe_id} skipped because a task or unsent draft is active."
        )
        return
    if decision.action == "run":
        window.recipe_steps = deque(decision.steps)
        window.recipe_mode = True
        window.next_recipe_step()
        return
    window.statusBar().showMessage(f"Recipe #{recipe_id} is due. Open Recipes and choose Run.")
    window.logs.appendPlainText(f"Scheduled recipe #{recipe_id} is due; waiting for an explicit Run action.")


def run_recipe(window: MainWindow) -> None:
    if window.is_busy():
        return
    selected = window.recipe_list.currentItem()
    if selected:
        row = selected.data(Qt.ItemDataRole.UserRole)
        window.recipe_steps = window.recipes_controller.parse_steps(row["steps"])
        window.recipe_mode = True
        window.next_recipe_step()


def next_recipe_step(window: MainWindow) -> None:
    step = window.recipes_controller.next_step(window.recipe_steps)
    if step is None:
        window.recipe_mode = False
        return
    if step["action"] == "image":
        window.image_prompt.setPlainText(step["prompt"])
        window.make_image()
    else:
        window.mode.setCurrentText(window.recipes_controller.mode_for(step))
        if step["action"] == "portfolio":
            window.project.setText(window.recipes_controller.project_name())
        window.composer.setPlainText(step["prompt"])
        window.send()


ACTIONS = (
    refresh_recipes,
    save_recipe,
    recipe_due,
    run_recipe,
    next_recipe_step,
)
