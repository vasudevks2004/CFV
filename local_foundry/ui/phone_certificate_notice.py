"""Local expiry notices never change phone trust or expose credentials."""

from __future__ import annotations

from typing import TYPE_CHECKING

from local_foundry.mobile_identity import PhoneIdentityError
from local_foundry.phone_identity_maintenance import renewal_notice

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

NOTICE_MILLISECONDS = 30000


def check_certificate(window: MainWindow) -> None:
    if window.closing:
        return
    try:
        status = window.mobile.identity.certificate_status()
    except PhoneIdentityError:
        _notice(window, "unavailable", "Phone certificate needs attention. Open Connect phone.")
        return
    if status is None or not status.renewal_due:
        return
    _notice(window, status.fingerprint, renewal_notice(status) + " Open Connect phone.")


def _notice(window: MainWindow, identity: str, message: str) -> None:
    key = identity + ":" + window._day()
    if window._certificate_notice_key == key:
        return
    window._certificate_notice_key = key
    window.statusBar().showMessage(message, NOTICE_MILLISECONDS)
