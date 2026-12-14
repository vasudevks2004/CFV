"""Unexpected diagnostics cannot leak exception payloads or user-controlled text."""

import logging

import pytest

from local_foundry.diagnostics import UNEXPECTED_FAILURE, log_expected, log_unexpected, safe_ui_failure


def test_log_contains_only_fixed_event_and_exception_type(caplog) -> None:
    private_payload = "pairing-token-should-never-appear"
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        log_unexpected("worker.response", ValueError(private_payload))
    record = caplog.records[-1]
    assert record.getMessage() == "event=worker.response error_type=ValueError"
    assert private_payload not in caplog.text
    assert record.args == ("worker.response", "ValueError")
    assert record.exc_info is None and record.stack_info is None


def test_logging_never_formats_or_retains_the_exception(caplog) -> None:
    class UnprintableError(Exception):
        def __str__(self) -> str:
            raise AssertionError("Exception contents must not be read")

    error = UnprintableError("private chat text")
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        log_unexpected("phone.request", error)
    assert "UnprintableError" in caplog.text
    assert all(value is not error for value in caplog.records[-1].args)


@pytest.mark.parametrize("event", ["private chat text", "token\nforged-log", "x" * 81, ""])
def test_invalid_context_is_replaced_without_logging_input(event: str, caplog) -> None:
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        log_unexpected(event, RuntimeError("secret"))
    assert caplog.records[-1].getMessage() == "event=unexpected error_type=RuntimeError"


def test_invalid_exception_class_name_is_replaced(caplog) -> None:
    error_type = type("private token text", (Exception,), {})
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        log_unexpected("worker.response", error_type("secret"))
    assert caplog.records[-1].getMessage() == "event=worker.response error_type=UnexpectedError"


def test_unexpected_ui_message_is_fixed_and_headless() -> None:
    assert safe_ui_failure() == UNEXPECTED_FAILURE
    assert "try again" in safe_ui_failure().lower()


def test_expected_cleanup_metadata_is_debug_level_and_has_no_payload(caplog) -> None:
    with caplog.at_level(logging.DEBUG, logger="naadan.ai.diagnostics"):
        log_expected("metrics.process_unavailable", OSError("private process text"))
    record = caplog.records[-1]
    assert record.levelno == logging.DEBUG
    assert record.getMessage() == "event=metrics.process_unavailable error_type=OSError"
    assert record.exc_info is None and "private" not in caplog.text
