"""Validate and remember actual Work output using the existing folder policy."""

from pathlib import Path

from local_foundry.security import FolderPolicy
from local_foundry.storage import Store

WORK_PATH_PARTS = 3
MAX_WORK_STEPS = 12
MAX_WORK_STEP_TITLE_LENGTH = 160


def valid_progress(value: object) -> list[dict] | None:
    if not isinstance(value, dict) or not isinstance(value.get("steps"), list):
        return None
    steps = value["steps"]
    if len(steps) <= MAX_WORK_STEPS and all(
        isinstance(step, dict)
        and isinstance(step.get("title"), str)
        and len(step["title"]) <= MAX_WORK_STEP_TITLE_LENGTH
        and step.get("state") in {"working", "queued", "finished", "stopped", "failed"}
        for step in steps
    ):
        return list(steps)
    return None


class WorkController:
    def __init__(self, root: Path, policy: FolderPolicy, store: Store) -> None:
        self.root, self.policy, self.store = root, policy, store

    def validate(self, value: str) -> tuple[Path, str]:
        candidate = Path(value)
        relative = candidate.relative_to(self.root) if candidate.is_absolute() else candidate
        if (
            len(relative.parts) != WORK_PATH_PARTS
            or relative.parts[0] != "work"
            or relative.name != "result.md"
        ):
            raise ValueError("Unexpected work result path")
        path = self.policy.path(relative)
        if not path.is_file():
            raise ValueError("The work result file is unavailable")
        return path, relative.as_posix()

    def save_reference(self, conversation: int | None, relative: str) -> None:
        if conversation is not None:
            self.store.set_setting(f"work_result:{conversation}", relative)

    def open_path(self, saved: Path) -> Path:
        path = self.policy.path(saved.relative_to(self.root))
        if not path.is_file() or path.name != "result.md":
            raise ValueError("The saved result file is no longer available.")
        return path

    def save_progress(
        self, conversation: int | None, message: int | None, state: str, steps: list[dict]
    ) -> None:
        if conversation is not None and message is not None:
            self.store.set_setting(
                f"work_steps:{conversation}",
                {
                    "message_id": message,
                    "state": state,
                    "steps": [dict(step) for step in steps],
                },
            )
