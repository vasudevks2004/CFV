"""Automatic local expiry prompts do not mutate trust or require Qt."""

from datetime import UTC, datetime
from types import SimpleNamespace

from local_foundry.mobile_identity import PhoneIdentityError
from local_foundry.phone_identity_maintenance import CertificateStatus
from local_foundry.ui.phone_certificate_notice import check_certificate


def _window(status):
    messages = []
    day = ["2026-12-10"]
    window = SimpleNamespace(
        closing=False,
        _certificate_notice_key="",
        _day=lambda: day[0],
        mobile=SimpleNamespace(identity=SimpleNamespace(certificate_status=lambda: status)),
        statusBar=lambda: SimpleNamespace(showMessage=lambda *args: messages.append(args)),
    )
    return window, messages, day


def test_automatic_expiry_prompt_is_once_per_day_and_does_not_rotate():
    status = CertificateStatus("a" * 64, datetime.now(UTC), 30, True, False)
    window, messages, day = _window(status)
    check_certificate(window)
    check_certificate(window)
    assert len(messages) == 1
    assert "expires in 30 days" in messages[0][0] and "Open Connect phone" in messages[0][0]
    day[0] = "2026-12-11"
    check_certificate(window)
    assert len(messages) == 2


def test_missing_or_not_due_identity_has_no_prompt():
    for status in (None, CertificateStatus("a" * 64, datetime.now(UTC), 31, False, False)):
        window, messages, _ = _window(status)
        check_certificate(window)
        assert messages == []


def test_expired_certificate_and_check_failure_are_actionable_and_private():
    status = CertificateStatus("a" * 64, datetime.now(UTC), 0, True, True)
    window, messages, _ = _window(status)
    check_certificate(window)
    assert "expired" in messages[-1][0]

    def fail():
        raise PhoneIdentityError("sensitive-fixture-data")

    window.mobile.identity.certificate_status = fail
    check_certificate(window)
    assert "Open Connect phone" in messages[-1][0]
    assert "sensitive-fixture-data" not in str(messages)


def test_closing_window_does_not_access_the_identity():
    window, messages, _ = _window(None)
    window.closing = True
    window.mobile = None
    check_certificate(window)
    assert messages == []
