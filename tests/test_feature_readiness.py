"""Readiness proves local prerequisites without loading models or generating."""

import json
from pathlib import Path

import pytest

from local_foundry import feature_readiness as readiness
from local_foundry.config import Config
from local_foundry.events import Cancellation, Cancelled


def manifest(name, **extra):
    return {"name": name, "size": 100_000_000, "digest": "a" * 64, **extra}


class Inventory:
    def __init__(self, models=None, error=None):
        self.models = models if models is not None else [manifest("qwen3.5:4b"), manifest("qwen2.5-coder:7b")]
        self.error = error
        self.calls = []

    def get(self, endpoint):
        self.calls.append(endpoint)
        if self.error:
            raise self.error
        return {"models": self.models}


@pytest.fixture
def tools(tmp_path, monkeypatch):
    for name in [
        "web-tools/source-guard.cjs",
        "node_modules/typescript/bin/tsc",
        "node_modules/html-validate/bin/html-validate.mjs",
        "node_modules/stylelint/bin/stylelint.mjs",
        "web-tools/htmlvalidate.json",
        "web-tools/stylelint.json",
    ]:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("fixed local test tool", encoding="utf-8")
    monkeypatch.setenv("NAADAN_TOOL_HOME", str(tmp_path))
    monkeypatch.setattr(readiness.shutil, "which", lambda name: "node.exe")
    monkeypatch.setattr(readiness, "worker_command", lambda *args: (["python.exe", "--probe"], {}))
    calls = []

    def process(command, cwd, cancel, timeout, env=None):
        calls.append((command, timeout))
        cancel.check()
        return {
            "returncode": 0,
            "output": "v22.14.0\n"
            if command[0] == "node.exe"
            else json.dumps({"passed": True, "probe": "browser-ready"}),
        }

    monkeypatch.setattr(readiness, "run_process", process)
    readiness._CACHE.clear()
    return calls


def test_readiness_is_granular_and_inventory_does_not_load_models(tools):
    api = Inventory([manifest("qwen3.5:4b")])
    result = readiness.check_readiness(Config(), api, force=True)
    assert result["chat"]["ready"]
    assert not result["website_generation"]["ready"]
    assert result["website_generation"]["action"] == "settings"
    assert result["website_tools"]["ready"]
    assert api.calls == ["/api/tags"]
    assert tools == [(["node.exe", "--version"], 5), (["python.exe", "--probe"], 15)]


@pytest.mark.parametrize(
    "model",
    [
        manifest("qwen3.5:4b", remote_model="upstream"),
        manifest("qwen3.5:4b", remote_host="private"),
        manifest("qwen3.5:4b", size=100),
        manifest("qwen3.5:4b", digest="bad"),
    ],
)
def test_nonlocal_or_incomplete_models_are_not_reported_ready(model, tools):
    result = readiness.check_readiness(Config(), Inventory([model]), force=True)
    assert not result["chat"]["ready"] and not result["website_generation"]["ready"]
    assert result["website_tools"]["ready"]


def test_connection_failure_does_not_hide_tool_readiness_or_leak_details(tools):
    result = readiness.check_readiness(
        Config(), Inventory(error=OSError("private endpoint token")), force=True
    )
    assert result["chat"]["action"] == "retry_connection"
    assert result["website_tools"]["ready"]
    assert "private" not in result["chat"]["message"]
    assert "private endpoint token" in result["chat"]["diagnostic"]


def test_successful_browser_proof_is_cached_and_force_rechecks(tools):
    first = readiness.require_tools(Cancellation())
    first["ready"] = False
    assert readiness.require_tools(Cancellation())["ready"]
    assert len(tools) == 2
    readiness.require_tools(Cancellation(), force=True)
    assert len(tools) == 4


def test_missing_validator_is_detected_before_browser_or_model_work(tools):
    Path(readiness.os.environ["NAADAN_TOOL_HOME"], "web-tools/source-guard.cjs").unlink()
    with pytest.raises(readiness.InfrastructureError) as error:
        readiness.require_tools(Cancellation(), force=True)
    assert error.value.code == "validators" and error.value.action == "setup_tools"
    assert not tools


@pytest.mark.parametrize(
    "output", ["", "not JSON", "[]", '{"passed":true}', '{"passed":false,"errors":["missing Chromium"]}']
)
def test_invalid_browser_receipts_fail_preflight(output, tools, monkeypatch):
    monkeypatch.setattr(
        readiness,
        "run_process",
        lambda argv, *args, **kwargs: {
            "returncode": 0,
            "output": "v22.14.0" if argv[0] == "node.exe" else output,
        },
    )
    with pytest.raises(readiness.InfrastructureError):
        readiness.require_tools(Cancellation(), force=True)


def test_cancelled_preflight_never_launches_tools(tools):
    cancel = Cancellation()
    cancel.stop()
    with pytest.raises(Cancelled):
        readiness.check_readiness(Config(), Inventory(), cancel)
    assert not tools


def test_real_local_browser_probe_is_bounded_and_returns_verified_receipt():
    # Real installed runtime check, independently of model output quality.
    result = readiness.require_tools(Cancellation(), force=True)
    assert result["ready"], result
