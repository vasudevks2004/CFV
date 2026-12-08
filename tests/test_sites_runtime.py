"""Infrastructure faults retain files and never consume code repair rounds."""

import json

import pytest

from local_foundry.events import Cancellation, State, Task
from local_foundry.feature_readiness import InfrastructureError
from local_foundry.webcheck import browser_check
from tests.test_feature_readiness import Inventory, manifest
from tests.test_sites import builder, sources

# Explicit re-export keeps this pytest fixture available to this module.
from tests.test_sites import library as library  # noqa: PLC0414


@pytest.mark.parametrize(
    "message,code",
    [
        ("Ollama HTTP 500: cudaMalloc failed: out of memory", "memory"),
        ("Ollama HTTP 503: runner unavailable", "connection"),
    ],
)
def test_model_runtime_failure_is_actionable_without_code_repair(
    library, tmp_path, monkeypatch, message, code
):
    service, model = builder(tmp_path, library, monkeypatch)
    site = library.create_site("Runtime failure", "Keep this request")
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(True)
        raise RuntimeError(message)

    monkeypatch.setattr(model, "structured", unavailable)
    with pytest.raises(InfrastructureError) as error:
        service.run(site["id"], "Keep this request", Task())
    assert error.value.code == code and len(calls) == 1
    assert library.get_site(site["id"])["last_attempt"]["rounds"] == 0


@pytest.mark.parametrize(
    "failure",
    [
        {"passed": False, "errors": ["Browser worker returned no result"]},
        {"passed": False, "errors": ["private worker path"], "infrastructure_error": "worker"},
        {"passed": False, "errors": ["private Chromium path"], "infrastructure_error": "browser"},
    ],
)
def test_worker_fault_stops_after_one_generation_and_retains_private_diagnostics(
    library, tmp_path, monkeypatch, failure
):
    site = library.create_site("Saved site", "Keep this complete request")
    service, model = builder(tmp_path, library, monkeypatch)
    monkeypatch.setattr(
        service, "check", lambda *args: {"passed": False, "reports": {"browser": dict(failure)}}
    )
    task = Task()
    with pytest.raises(InfrastructureError):
        service.run(site["id"], "Keep this complete request", task)
    assert len(model.calls) == 2 and task.state == State.FAILED
    saved = library.get_site(site["id"])
    assert saved["last_attempt"]["rounds"] == 1
    assert "private" not in json.dumps(saved)
    folder = library.root / site["id"] / "attempts" / saved["last_attempt"]["id"]
    assert (
        json.loads((folder / "attempt.json").read_text(encoding="utf-8"))["prompt"]
        == "Keep this complete request"
    )
    assert (folder / "round-1" / "index.html").read_text(encoding="utf-8") == sources()["index.html"]
    assert (folder / "round-1" / "checks.json").is_file()


def test_missing_selected_model_is_detected_before_generation(library, tmp_path, monkeypatch):
    site = library.create_site("Model unavailable", "Keep my request")
    service, model = builder(tmp_path, library, monkeypatch)
    inventory = Inventory([manifest(service.config.model)])
    monkeypatch.setattr(model, "get", inventory.get, raising=False)
    with pytest.raises(InfrastructureError) as error:
        service.run(site["id"], "Keep my request", Task())
    assert error.value.code == "model" and not model.calls
    assert library.retained_request(site["id"]) == "Keep my request"
    assert library.get_site(site["id"])["last_attempt"]["rounds"] == 0


def test_storage_error_preserves_current_checked_version_and_accepted_request(library, tmp_path, monkeypatch):
    site = library.create_site("Keep good version", "First request")
    service, model = builder(tmp_path, library, monkeypatch)
    try:
        good = service.run(site["id"], "First request", Task())
        calls = len(model.calls)
        monkeypatch.setattr(
            library, "save_sources", lambda *args: (_ for _ in ()).throw(OSError("private disk path"))
        )
        with pytest.raises(InfrastructureError) as error:
            service.run(site["id"], "A new request to keep", Task())
        assert error.value.code == "storage" and len(model.calls) == calls + 2
        saved = library.get_site(site["id"])
        assert saved["current_version_id"] == good["version_id"] and len(saved["versions"]) == 1
        assert library.retained_request(site["id"]) == "A new request to keep"
        assert "private disk path" not in json.dumps(saved)
        assert library.get_bundle(site["id"]) == sources()
    finally:
        service.close_preview()


@pytest.mark.parametrize("output", ["", "private traceback", "[]", '{"passed": "yes", "errors":[]}'])
def test_browser_transport_receipts_are_typed_as_infrastructure(tmp_path, monkeypatch, output):
    monkeypatch.setattr("local_foundry.webcheck.worker_command", lambda *args: (["unused"], {}))
    monkeypatch.setattr(
        "local_foundry.webcheck.run_process", lambda *args: {"returncode": 0, "output": output}
    )
    result = browser_check(tmp_path, "http://127.0.0.1:1", [], Cancellation())
    assert not result["passed"] and result["infrastructure_error"] == "worker"
