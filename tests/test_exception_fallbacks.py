"""Known fallbacks remain actionable; callback faults never prevent other cleanup."""

import logging
from threading import get_ident
from types import SimpleNamespace

import pytest

from local_foundry import diagrams, feature_readiness, runtime_health
from local_foundry.config import Config
from local_foundry.events import Cancellation


def test_cancellation_callbacks_keep_original_order_and_calling_thread():
    cancel = Cancellation()
    calls = []
    current = get_ident()
    cancel.add(lambda: calls.append(("first", get_ident())))
    cancel.add(lambda: calls.append(("second", get_ident())))
    cancel.add(lambda: calls.append(("third", get_ident())))
    cancel.stop()
    cancel.stop()
    assert calls == [("first", current), ("second", current), ("third", current)]
    assert cancel.event.is_set() and cancel._callbacks == []


def test_faulty_cancellation_callbacks_all_run_and_log_no_error_contents(caplog):
    cancel = Cancellation()
    calls = []

    def first():
        calls.append("first")
        raise LookupError("Private first fixture chat text")

    def second():
        calls.append("second")
        raise RuntimeError("Private second fixture credential")

    cancel.add(first)
    cancel.add(second)
    cancel.add(lambda: calls.append("last"))
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"), pytest.raises(RuntimeError):
        cancel.stop()
    assert calls == ["first", "second", "last"]
    assert cancel.event.is_set() and cancel._callbacks == []
    assert "Private first" not in caplog.text and "Private second" not in caplog.text
    assert "event=cancellation.callback error_type=LookupError" in caplog.text
    assert "event=cancellation.callback error_type=RuntimeError" in caplog.text


def test_many_cancellation_callbacks_use_no_recursive_cleanup():
    cancel = Cancellation()
    calls = []
    for number in range(1500):
        cancel.add(lambda value=number: calls.append(value))
    cancel.stop()
    assert calls == list(range(1500))


def test_failed_inventory_keeps_safe_readiness_and_metadata_only_logs(caplog):
    def unavailable(_path):
        raise ValueError("Private fixture inventory contents")

    api = SimpleNamespace(get=unavailable)
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        chat, generation = feature_readiness.model_readiness(Config(), api, Cancellation())
    assert not chat["ready"] and not generation["ready"]
    assert chat["action"] == generation["action"] == "retry_connection"
    assert "Private fixture" not in caplog.text
    assert "event=readiness.model_inventory error_type=ValueError" in caplog.text


def test_unknown_inventory_programming_fault_is_left_for_the_actual_worker_boundary():
    def unexpected(_path):
        raise AttributeError("Controlled programming fault")

    with pytest.raises(AttributeError):
        feature_readiness.model_readiness(Config(), SimpleNamespace(get=unexpected), Cancellation())


def test_chart_validation_still_reports_failure_without_logging_spec_contents(caplog):
    outcomes = []
    panel = SimpleNamespace(pending=None, completed=lambda *args: outcomes.append(args), ready=False)
    spec = {"kind": "invalid-fixture", "source": "Private fixture diagram", "explanation": "A fixture"}
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        diagrams.DiagramPanel.render_spec(panel, spec)
    assert panel.pending is spec
    assert outcomes and outcomes[0][0] is False
    assert "Private fixture" not in caplog.text
    assert "event=diagram.render error_type=ValidationError" in caplog.text


def test_runtime_check_known_invalid_payload_keeps_history_available(tmp_path, monkeypatch, caplog):
    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def get(self, _path):
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: "Private fixture response")

    monkeypatch.setattr(runtime_health.httpx, "Client", lambda **_kwargs: Client())
    health = runtime_health.RuntimeHealth("http://127.0.0.1:11434", tmp_path)
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        result = health.check(recover=False)
    assert result == (False, "Local AI unavailable · history and drafts are still available")
    assert health.process is None
    assert "Private fixture response" not in caplog.text
    assert "event=runtime.health error_type=ValueError" in caplog.text
