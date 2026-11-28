import json

import pytest

from local_foundry.benchmark import CODE_CASES, TOOL_CASES, run, safe_expression
from local_foundry.events import Cancellation, Cancelled, State, Task
from local_foundry.ollama import Ollama
from local_foundry.security import Approvals, FolderPolicy, PolicyError


def test_benchmark_fixtures():
    assert len(TOOL_CASES) == 20
    assert len(CODE_CASES) == 10
    for _, reference, pairs in CODE_CASES:
        for a, b in pairs:
            safe_expression(reference, a, b)
    with pytest.raises(ValueError):
        safe_expression("__import__('os').system('echo bad')", 1, 2)
    with pytest.raises(ValueError):
        safe_expression("10**1000000", 1, 2)


def test_offline_gate(tmp_path, monkeypatch):
    monkeypatch.setattr("local_foundry.benchmark.active_adapters", lambda: ["Wi-Fi"])
    result = run(tmp_path, "http://127.0.0.1:11434", [], [2048])
    assert result["blocked"]
    assert result["lineup"] is None
    assert json.loads((tmp_path / "benchmark.json").read_text())["rows"] == []


def test_path_policy(tmp_path):
    policy = FolderPolicy([tmp_path])
    assert policy.path("project/index.html") == tmp_path / "project/index.html"
    for path in ["../escape.txt", ".git/config", "file.txt:stream", "CON.txt", "bad. "]:
        with pytest.raises(PolicyError):
            policy.path(path)


def test_approval_scoped_single_use():
    approvals = Approvals()
    payload = {"path": "a"}
    token = approvals.issue("delete", payload)
    approvals.consume(token, "delete", payload)
    with pytest.raises(PolicyError):
        approvals.consume(token, "delete", payload)
    with pytest.raises(PolicyError):
        approvals.consume(approvals.issue("delete", payload), "delete", {"path": "b"})


def test_events_and_cancel():
    task = Task()
    task.transition(State.WORKING)
    task.transition(State.WAITING)
    task.transition(State.WORKING)
    task.transition(State.FINISHED)
    with pytest.raises(ValueError):
        task.transition(State.WORKING)
    cancellation = Cancellation()
    called = []
    cancellation.add(lambda: called.append(True))
    cancellation.stop()
    assert called == [True]
    with pytest.raises(Cancelled):
        cancellation.check()


def test_ollama_loopback_only():
    with pytest.raises(ValueError):
        Ollama("https://example.com")


def test_malformed_json_retries(monkeypatch):
    api = Ollama()
    attempts = []
    def stream(*args, **kwargs):
        attempts.append(True)
        yield {"message": {"content": "invalid"}}
    monkeypatch.setattr(api, "stream", stream)
    with pytest.raises(ValueError, match="3 attempts"):
        api.structured("test", [], {"type": "object"}, Cancellation())
    assert len(attempts) == 3
