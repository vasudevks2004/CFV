"""Cancellation failures cannot prevent later callbacks or leak their payloads."""

import logging

from local_foundry.cancellation_worker import run, start
from local_foundry.events import Cancellation


def test_cancel_attempts_all_callbacks_and_surfaces_only_safe_failure(caplog) -> None:
    cancel = Cancellation()
    completed = []
    notices = []

    def failing_callback():
        completed.append("first")
        raise KeyError("private callback token and chat text")

    cancel.add(failing_callback)
    cancel.add(lambda: completed.append("second"))
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        run(cancel, notices.append)
    assert cancel.event.is_set() and completed == ["first", "second"]
    assert len(notices) == 1 and "private" not in notices[0]
    assert "event=cancellation.worker error_type=KeyError" in caplog.text
    assert "private" not in caplog.text


def test_cancel_success_does_not_emit_a_failure_and_keeps_thread_identity() -> None:
    cancel = Cancellation()
    completed = []
    notices = []
    cancel.add(lambda: completed.append("done"))
    worker = start(cancel, notices.append, name="naadan-test-stop")
    worker.join(timeout=3)
    assert not worker.is_alive() and worker.daemon and worker.name == "naadan-test-stop"
    assert cancel.event.is_set() and completed == ["done"] and notices == []
