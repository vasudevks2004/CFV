"""Per-attempt state shared by the bounded Sites generation steps."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from local_foundry.events import Task

if TYPE_CHECKING:
    from local_foundry.sites import SiteBuilder


@dataclass
class BuildState:
    builder: SiteBuilder
    site_id: str
    prompt: str
    task: Task
    started: float = field(default_factory=time.monotonic)
    attempt_id: str | None = None
    attempt_folder: Path | None = None
    rounds: int = 0
    final: dict = field(default_factory=lambda: {"passed": False})
    current: dict = field(default_factory=dict)
    previous: dict | None = None
    spec: dict = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)

    @property
    def folder(self) -> Path:
        if self.attempt_folder is None:
            raise RuntimeError("The website attempt has not started.")
        return self.attempt_folder

    @property
    def identifier(self) -> str:
        if self.attempt_id is None:
            raise RuntimeError("The website attempt has not started.")
        return self.attempt_id
