import json
import shutil
from pathlib import Path

from local_foundry.config import ROOT, Config
from local_foundry.events import State, Task
from local_foundry.ollama import Ollama
from local_foundry.storage import Store
from local_foundry.workflow import PortfolioWorkflow

CHECKS = [
    {"selector": "#projects", "action": "visible"},
    {"selector": "#theme-toggle", "action": "click", "expected_text": "Dark theme"},
    {"selector": ".project-card", "action": "visible"},
]


def template_bundle():
    return {
        "files": [
            {"path": name, "content": (ROOT / "templates/portfolio" / name).read_text(encoding="utf-8")}
            for name in ["index.html", "style.css", "app.js"]
        ]
    }


def test_template_passes_real_checks(tmp_path):
    folder = tmp_path / "site"
    shutil.copytree(ROOT / "templates/portfolio", folder)
    config = Config(home=tmp_path / "data", project_root=tmp_path)
    store = Store(config.home / "test.sqlite")
    workflow = PortfolioWorkflow(config, Ollama(), store)
    task = Task()
    task.transition(State.WORKING)
    try:
        report = workflow.check(folder, CHECKS, task)
        assert report["passed"], json.dumps(report, indent=2)
    finally:
        workflow.close_preview()
        store.close()


def test_workflow_uses_real_checks_and_git_with_model_fixture(tmp_path, monkeypatch):
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "test.sqlite")
    api = Ollama()
    replies = iter(
        [{"title": "Sample", "summary": "A sample portfolio", "acceptance": CHECKS}, template_bundle()]
    )
    monkeypatch.setattr(api, "structured", lambda *args, **kwargs: next(replies))
    workflow = PortfolioWorkflow(config, api, store)
    task = Task()
    try:
        result = workflow.run("Build a portfolio", config.project_root / "portfolio", task)
        assert result["passed"]
        assert task.state == State.FINISHED
        assert (Path(result["folder"]) / ".git/HEAD").exists()
        assert store.rows("SELECT * FROM tasks")
    finally:
        workflow.close_preview()
        store.close()


def test_workflow_caps_repairs_and_never_commits_failures(tmp_path, monkeypatch):
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "test.sqlite")
    api = Ollama()
    calls = []

    def structured(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            return {"title": "Sample", "summary": "Sample", "acceptance": CHECKS}
        return template_bundle()

    monkeypatch.setattr(api, "structured", structured)
    workflow = PortfolioWorkflow(config, api, store)
    monkeypatch.setattr(workflow, "check", lambda *args: {"passed": False, "errors": ["deliberate failure"]})
    result = workflow.run("Build", config.project_root / "portfolio", Task())
    assert not result["passed"] and len(calls) == 6
    assert not list((config.project_root / "portfolio/.git/refs/heads").glob("*"))
    store.close()
