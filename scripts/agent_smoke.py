"""Real model tool call smoke test in a new allowlisted folder."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.agent import Agent
from local_foundry.config import ROOT, Config
from local_foundry.events import Task
from local_foundry.ollama import Ollama
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.tools import Registry


def main():
    config = Config()
    config.prepare()
    folder = config.project_root / f"agent-smoke-{time.time_ns()}"
    folder.mkdir()
    task = Task(lambda event: print(json.dumps(event), flush=True))
    api = Ollama("http://127.0.0.1:11435")
    registry = Registry(FolderPolicy([folder]), Approvals(), task.cancel)
    report = {}
    try:
        report["answer"] = Agent(api, registry, lambda action, payload: None).run(
            "qwen3.5:4b",
            [
                {
                    "role": "user",
                    "content": (
                        "Use the write_file tool to create hello.txt containing exactly local tools work. "
                        "Then read it back and report the real content. Use relative paths."
                    ),
                }
            ],
            task,
        )
        report["passed"] = (folder / "hello.txt").read_text(encoding="utf-8") == "local tools work" and any(
            event.kind == "tool_result" and "verified_readback" in event.text for event in task.events
        )
    except Exception as exc:
        report.update(passed=False, error=str(exc))
    finally:
        api.unload()
    report["events"] = [vars(event) for event in task.events]
    (ROOT / "artifacts/agent-smoke.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
