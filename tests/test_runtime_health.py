"""Bounded model-runtime recovery with explicit in-process HTTP fixtures."""

from types import SimpleNamespace

import httpx
import pytest

import local_foundry.runtime_health as runtime


def fake_http(monkeypatch, response):
    real_client = httpx.Client

    def handler(request):
        if isinstance(response, Exception):
            raise response
        return httpx.Response(200, json=response)

    monkeypatch.setattr(
        runtime.httpx,
        "Client",
        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(handler)),
    )


def test_ready_runtime_does_not_spawn_another_process(monkeypatch, tmp_path):
    fake_http(monkeypatch, {"version": "fixture-version"})
    monkeypatch.setattr(
        runtime.subprocess, "Popen", lambda *args, **kwargs: pytest.fail("Duplicate runtime spawned")
    )
    assert runtime.RuntimeHealth("http://127.0.0.1:11435", tmp_path).check() == (True, "Local AI ready")


@pytest.mark.parametrize("response", [{"version": ""}, [], {"unexpected": "shape"}])
def test_invalid_runtime_response_is_not_ready(monkeypatch, tmp_path, response):
    fake_http(monkeypatch, response)
    ready, message = runtime.RuntimeHealth("http://127.0.0.1:11435", tmp_path).check(recover=False)
    assert not ready
    assert "history and drafts" in message


def test_recovery_uses_backoff_and_does_not_replace_running_child(monkeypatch, tmp_path):
    fake_http(monkeypatch, httpx.ConnectError("Local runtime fixture unavailable"))
    clock = [100.0]
    monkeypatch.setattr(runtime, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(runtime.shutil, "which", lambda command: "fixture-ollama.exe")
    children = []

    def spawn(args, **kwargs):
        child = SimpleNamespace(poll=lambda: None)
        children.append((child, args, kwargs["env"]))
        return child

    monkeypatch.setattr(runtime.subprocess, "Popen", spawn)
    health = runtime.RuntimeHealth("http://127.0.0.1:11435", tmp_path)
    assert not health.check()[0]
    assert len(children) == 1
    assert children[0][2]["OLLAMA_HOST"] == "127.0.0.1:11435"
    assert children[0][2]["OLLAMA_NO_CLOUD"] == "1"
    assert not health.check()[0]
    assert len(children) == 1
    clock[0] += 6
    assert not health.check()[0]
    assert len(children) == 1


def test_missing_runtime_keeps_history_available(monkeypatch, tmp_path):
    fake_http(monkeypatch, httpx.ConnectError("Local runtime fixture unavailable"))
    monkeypatch.setattr(runtime.shutil, "which", lambda command: None)
    ready, message = runtime.RuntimeHealth("http://127.0.0.1:11435", tmp_path).check()
    assert not ready and "missing" in message
