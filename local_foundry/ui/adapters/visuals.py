"""Visuals widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QTimer

from local_foundry.events import State, Task

if TYPE_CHECKING:
    from local_foundry.diagrams import DiagramPanel
    from local_foundry.ui.main_window import MainWindow

MAX_VISUAL_REPAIR_ATTEMPTS = 3


def diagram(window: MainWindow) -> DiagramPanel:
    if window.visual_panel is None:
        from local_foundry.diagrams import DiagramPanel

        window.visual_panel = DiagramPanel()
        window.visual_panel.outcome.connect(window.visual_outcome)
        window.workspace_tabs.addTab(window.visual_panel, "Explain")
    window.show_workspace()
    window.workspace_tabs.setCurrentWidget(window.visual_panel)
    return cast("DiagramPanel", window.visual_panel)


def explain(window: MainWindow, prompt: str) -> None:
    window.diagram()
    window.visual_attempts = 0
    window.visual_history = [
        {
            "role": "system",
            "content": (
                "Explain using a local visualization. Return JSON kind mermaid, "
                "chart, or math; source is Mermaid text, JSON chart spec, or "
                "KaTeX. Add plain explanation. Chart spec is "
                "{type:bar|line|pie|doughnut,labels:string[],datasets:[{label:stri"
                "ng,data:number[]}]}. No HTML, URLs, click directives, JS, "
                "callbacks, or external resources."
            ),
        },
        {"role": "user", "content": prompt},
    ]
    window.request_visual()


def request_visual(window: MainWindow) -> None:
    from local_foundry.diagrams import VISUAL_SCHEMA

    def operation(task: Task) -> dict:
        task.transition(State.WORKING, "Creating a local explanation")
        return cast(
            dict,
            window.api.structured(
                window.config.model,
                window.visual_history,
                VISUAL_SCHEMA,
                task.cancel,
                context=window.config.context,
            ),
        )

    def result(spec: dict) -> None:
        window.visual_spec = spec
        language = {"mermaid": "mermaid", "chart": "json", "math": "latex"}[spec["kind"]]
        window.show_result(spec["explanation"] + "\n\n```" + language + "\n" + spec["source"] + "\n```")
        QTimer.singleShot(100, lambda: window.diagram().render_spec(spec))

    window.start_job(operation, result)


def visual_outcome(window: MainWindow, ok: bool, error: str) -> None:
    if ok:
        window.visual_spec = None
        return
    if window.visual_spec is None:
        return
    if window.visual_attempts >= MAX_VISUAL_REPAIR_ATTEMPTS:
        window.errors.appendPlainText(
            "Visualization repair limit reached. Showing source and text explanation."
        )
        window.visual_spec = None
        return
    window.visual_attempts += 1
    window.visual_history.extend(
        [
            {"role": "assistant", "content": json.dumps(window.visual_spec)},
            {
                "role": "user",
                "content": "Repair syntax using this renderer error (data): " + error[:2000],
            },
        ]
    )
    QTimer.singleShot(150, window.request_visual)


ACTIONS = (
    diagram,
    explain,
    request_visual,
    visual_outcome,
)
