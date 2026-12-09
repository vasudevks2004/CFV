"""Public job errors are reconstructed from bounded messages, never exception payloads."""

import pytest

from local_foundry.feature_readiness import InfrastructureError
from local_foundry.site_job_contracts import _failure_message


@pytest.mark.parametrize(
    "error",
    [RuntimeError("private model token"), ValueError("private chat text"), OSError("private disk path")],
)
def test_job_error_does_not_echo_exception_payload(error: Exception) -> None:
    assert "private" not in _failure_message(error)


def test_infrastructure_error_attribute_cannot_inject_private_text() -> None:
    error = InfrastructureError("storage", "private diagnostic")
    error.user_message = "private mutated attribute"
    assert _failure_message(error) == str(InfrastructureError("storage"))
    assert "private" not in _failure_message(error)


@pytest.mark.parametrize("code", ["unknown private code", []])
def test_untrusted_infrastructure_code_is_bounded_before_publication(code) -> None:
    error = InfrastructureError("storage")
    error.code = code
    assert _failure_message(error) == str(InfrastructureError("worker"))


def test_known_prerequisite_error_keeps_actionable_text_without_private_suffix() -> None:
    message = _failure_message(RuntimeError("Website checks need Node.js. private suffix"))
    assert "Node.js" in message and "private" not in message


def test_public_failure_does_not_invoke_untrusted_exception_formatter() -> None:
    class UnprintableError(Exception):
        def __str__(self) -> str:
            raise AssertionError("An unexpected exception must not be formatted.")

    assert _failure_message(UnprintableError("private token")) == _failure_message(Exception())
