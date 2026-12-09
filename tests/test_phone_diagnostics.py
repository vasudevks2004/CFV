"""Phone boundary errors are safe in public responses and diagnostic metadata."""

import logging
from contextlib import closing
from types import SimpleNamespace
from uuid import uuid4

from local_foundry.config import Config
from local_foundry.mobile_bridge import MobileBridge, _Handler
from local_foundry.phone_connection_worker import run_connection_check
from local_foundry.storage import Store


def test_phone_worker_logs_type_without_model_payload(tmp_path, caplog) -> None:
    payload = "private chat and pairing token must stay out of diagnostics"

    class FailingAPI:
        def stream(self, *args, **kwargs):
            raise RuntimeError(payload)
            yield  # pragma: no cover

    config = Config(home=tmp_path / "profile", project_root=tmp_path / "projects")
    config.prepare()
    with closing(Store(config.home / "test.sqlite3")) as store:
        bridge = MobileBridge(FailingAPI(), store, config)
        row, _ = store.accept_phone_job(str(uuid4()), "digest", str(uuid4()), "Fixture", None, "chat")
        job = bridge._saved_job(row)
        with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
            bridge._run_job(job, "fixture", 4096)
        assert job.state == "failed"
        assert "could not complete" in job.error
        assert payload not in job.error and payload not in caplog.text
        assert "event=phone.response error_type=RuntimeError" in caplog.text
        bridge.close()


def test_phone_request_boundary_logs_type_and_returns_only_safe_payload(caplog) -> None:
    payload = "private request must not appear in diagnostics"

    def fail(*_args):
        raise TypeError(payload)

    handler = object.__new__(_Handler)
    handler.server = SimpleNamespace(
        bridge=SimpleNamespace(_authenticate=lambda _: None, _allowed_hosts={"localhost"}, _route=fail)
    )
    handler.headers = {"Host": "localhost"}
    handler.path = "/v1/status"
    responses = []
    handler._json = lambda status, body: responses.append((status, body))
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        handler._dispatch("GET")
    assert responses == [(500, {"error": "The laptop could not complete this phone request."})]
    assert payload not in caplog.text
    assert "event=phone.request error_type=TypeError" in caplog.text


def test_phone_connection_worker_logs_safe_metadata_and_returns_safe_result(caplog) -> None:
    payload = "private local connection data"

    def fail():
        raise RuntimeError(payload)

    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        result = run_connection_check(fail)
    assert not result["ok"] and "connection check" in result["error"]
    assert payload not in str(result) and payload not in caplog.text
    assert "event=phone.connection_check error_type=RuntimeError" in caplog.text
