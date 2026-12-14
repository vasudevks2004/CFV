"""Prove process admission ordering and safe worker failure boundaries."""

import json
import logging
import os
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from local_foundry import browser_worker, process_windows, processes
from local_foundry.events import Cancellation


@pytest.fixture
def windows_supervision(monkeypatch):
    calls = []
    job = SimpleNamespace(Close=lambda: calls.append("close job"))
    proc = SimpleNamespace(Close=lambda: calls.append("close process"))
    thread = SimpleNamespace(Close=lambda: calls.append("close thread"))
    win_job = SimpleNamespace(
        AssignProcessToJobObject=lambda *_: calls.append("assign job"),
        TerminateJobObject=lambda *_: calls.append("terminate job"),
    )
    win_process = SimpleNamespace(ResumeThread=lambda *_: calls.append("resume thread"))
    monkeypatch.setitem(sys.modules, "win32job", win_job)
    monkeypatch.setitem(sys.modules, "win32process", win_process)
    monkeypatch.setattr(process_windows, "_create_job", lambda: calls.append("create job") or job)
    monkeypatch.setattr(process_windows, "_startup", lambda *_: calls.append("startup") or object())
    monkeypatch.setattr(
        process_windows,
        "_create_suspended",
        lambda *_: calls.append("create suspended") or (proc, thread, 1, 2),
    )

    def wait(_proc, cancel, _started, _timeout):
        assert len(cancel._callbacks) == 1
        calls.append("wait")
        return 0

    monkeypatch.setattr(process_windows, "_wait", wait)
    return calls, win_job


def test_suspended_process_enters_job_before_resume_with_cancellation_registered(
    windows_supervision, monkeypatch
):
    calls, _job = windows_supervision
    cancel = Cancellation()

    def resume(_thread):
        assert len(cancel._callbacks) == 1
        calls.append("resume thread")

    monkeypatch.setattr(sys.modules["win32process"], "ResumeThread", resume)
    assert process_windows.run(["inert.exe"], Path(), cancel, 1, {}, BytesIO(), BytesIO(), 0) == 0
    assert calls == [
        "create job",
        "startup",
        "create suspended",
        "assign job",
        "resume thread",
        "wait",
        "close job",
        "close thread",
        "close process",
    ]
    assert cancel._callbacks == []


def test_job_assignment_failure_never_resumes_the_child(windows_supervision, monkeypatch):
    calls, job = windows_supervision

    def denied(*_args):
        calls.append("assign denied")
        raise OSError("Controlled job assignment failure")

    monkeypatch.setattr(job, "AssignProcessToJobObject", denied)
    with pytest.raises(OSError):
        process_windows.run(["inert.exe"], Path(), Cancellation(), 1, {}, BytesIO(), BytesIO(), 0)
    assert "resume thread" not in calls and "wait" not in calls
    assert calls[-3:] == ["close job", "close thread", "close process"]


def test_process_creation_flags_remain_suspended_and_windowless(monkeypatch):
    seen = []
    constants = SimpleNamespace(CREATE_SUSPENDED=4, CREATE_NO_WINDOW=8)
    native = SimpleNamespace(CreateProcess=lambda *args: seen.append(args) or (1, 2, 3, 4))
    monkeypatch.setitem(sys.modules, "win32con", constants)
    monkeypatch.setitem(sys.modules, "win32process", native)
    startup = object()
    assert process_windows._create_suspended(
        ["inert.exe", "a b"], Path("owned"), {"LOCAL": "1"}, startup
    ) == (1, 2, 3, 4)
    assert seen[0][5] == constants.CREATE_SUSPENDED | constants.CREATE_NO_WINDOW
    assert seen[0][4] is True
    assert seen[0][6:] == ({"LOCAL": "1"}, "owned", startup)


def test_process_environment_preserves_runtime_choice_and_removes_git_injection(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_EXTERNAL_DIFF", "inert-helper")
    result = processes._environment({"NAADAN_TOOL_PYTHON": "inert-python.exe"})
    assert "GIT_CONFIG_COUNT" not in result and "GIT_EXTERNAL_DIFF" not in result
    assert result["NAADAN_TOOL_PYTHON"] == "inert-python.exe"
    assert result["GIT_CONFIG_GLOBAL"] == os.devnull
    assert result["GIT_CONFIG_NOSYSTEM"] == "1" and result["GIT_TERMINAL_PROMPT"] == "0"


def test_browser_worker_unexpected_failure_is_metadata_only(tmp_path, monkeypatch, caplog):
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"url": "http://127.0.0.1:12345", "checks": []}))

    def unexpected(_spec):
        raise RuntimeError("Private fixture chat and credential must not leave the worker boundary")

    monkeypatch.setattr(browser_worker, "audit", unexpected)
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        result = browser_worker.main([str(request)])
    assert result["passed"] is False
    assert result["errors"] == ["Something went wrong. Please try again."]
    assert "Private fixture" not in json.dumps(result) + caplog.text
    assert "event=browser.worker error_type=RuntimeError" in caplog.text


def test_browser_probe_keeps_actionable_known_prerequisite_error(monkeypatch):
    def unavailable():
        raise browser_worker.BrowserUnavailable("Controlled missing browser runtime")

    monkeypatch.setattr(browser_worker, "probe", unavailable)
    assert browser_worker.main(["--probe"]) == {
        "passed": False,
        "errors": ["Controlled missing browser runtime"],
        "infrastructure_error": "browser",
    }
