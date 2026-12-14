"""Failures preserve task state and surface safe messages without payload logging."""

import json
import logging

import pytest

from local_foundry.agent import Agent
from local_foundry.config import Config
from local_foundry.desktop import report_exception
from local_foundry.events import State, Task
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.storage import Store
from local_foundry.tools import Registry
from local_foundry.workflow import PortfolioWorkflow


class FailingAPI:
    def structured(self, *args, **kwargs):
        raise RuntimeError("private chat and model token")


def test_agent_failure_retains_failed_state_without_putting_payload_in_events(tmp_path) -> None:
    task = Task()
    registry = Registry(FolderPolicy([tmp_path]), Approvals(), task.cancel)
    with pytest.raises(RuntimeError):
        Agent(FailingAPI(), registry, lambda *_: None).run("fixture", [], task)
    assert task.state == State.FAILED
    assert all("private" not in event.text for event in task.events)


def test_portfolio_failure_persists_safe_failed_task_events(tmp_path) -> None:
    config = Config(home=tmp_path / "profile", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "test.sqlite3")
    task = Task()
    try:
        workflow = PortfolioWorkflow(config, FailingAPI(), store)
        with pytest.raises(RuntimeError):
            workflow.run("Fixture request", config.project_root / "new-project", task)
        assert task.state == State.FAILED
        assert all("private" not in event.text for event in task.events)
        saved = store.rows("SELECT events FROM tasks")
        assert saved and "private" not in json.dumps(saved)
    finally:
        store.close()


def test_desktop_exception_hook_logs_only_metadata_and_surfaces_fixed_text(monkeypatch, caplog) -> None:
    notices = []
    monkeypatch.setattr("local_foundry.desktop._show_error", notices.append)
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        report_exception(RuntimeError, RuntimeError("private chat and token"), None)
    assert len(notices) == 1 and "private" not in notices[0]
    assert "event=desktop.ui error_type=RuntimeError" in caplog.text and "private" not in caplog.text
