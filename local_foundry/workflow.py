from pathlib import Path

from local_foundry import portfolio_generation
from local_foundry.config import Config
from local_foundry.events import Cancelled, Task
from local_foundry.ollama import Ollama
from local_foundry.portfolio_contracts import CHECK_SCHEMA as CHECK_SCHEMA  # noqa: PLC0414
from local_foundry.portfolio_contracts import FILES_SCHEMA as FILES_SCHEMA  # noqa: PLC0414
from local_foundry.portfolio_contracts import SPEC_SCHEMA as SPEC_SCHEMA  # noqa: PLC0414
from local_foundry.processes import run_process
from local_foundry.storage import Store
from local_foundry.webcheck import Preview, browser_check, lint_commands, static_check


class PortfolioWorkflow:
    def __init__(self, config: Config, api: Ollama, store: Store) -> None:
        self.config, self.api, self.store = config, api, store
        self.preview: Preview | None = None

    def close_preview(self) -> None:
        if self.preview:
            self.preview.close()
            self.preview = None

    def run(self, prompt: str, folder: Path, task: Task) -> dict:
        return portfolio_generation.run(self, prompt, folder, task)

    def check(self, folder: Path, acceptance: list[dict], task: Task) -> dict:
        reports: dict = {"static": static_check(folder)}
        if not reports["static"]["passed"]:
            return {"passed": False, "reports": reports}
        commands = lint_commands(folder)
        for name, argv in commands.items():
            task.cancel.check()
            try:
                result = run_process(argv, folder, task.cancel)
                reports[name] = {"passed": result["returncode"] == 0, **result}
                if name == "js_policy" and not reports[name]["passed"]:
                    return {"passed": False, "reports": reports}
            except Cancelled:
                raise
            except (OSError, RuntimeError, ValueError) as exc:
                reports[name] = {"passed": False, "errors": [str(exc)]}
        self.close_preview()
        self.preview = Preview(folder)
        task.emit("preview", self.preview.url)
        reports["browser"] = browser_check(folder, self.preview.url, acceptance, task.cancel)
        return {"passed": all(item["passed"] for item in reports.values()), "reports": reports}
