"""Explicit phone credential and certificate actions in the connection dialog."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QMessageBox, QPushButton, QVBoxLayout

from local_foundry.mobile_identity import PhoneIdentityError
from local_foundry.phone_identity_maintenance import renewal_notice

if TYPE_CHECKING:
    from local_foundry.phone_setup import MobileSetup

CERTIFICATE_REFRESH_SECONDS = 60


def build_maintenance(dialog: MobileSetup, layout: QVBoxLayout) -> None:
    from local_foundry.phone_setup_widgets import caption

    dialog.certificate_notice = caption("")
    layout.addWidget(dialog.certificate_notice)
    dialog.maintenance_notice = caption("")
    layout.addWidget(dialog.maintenance_notice)
    dialog.rotate_button = QPushButton("Rotate phone credential")
    dialog.rotate_button.clicked.connect(dialog.rotate_credential)
    layout.addWidget(dialog.rotate_button)
    dialog.disable = QPushButton("Pause phone access")
    dialog.disable.clicked.connect(dialog.stop)
    layout.addWidget(dialog.disable)
    dialog.renew_button = QPushButton("Renew phone certificate…")
    dialog.renew_button.clicked.connect(dialog.renew_certificate)
    dialog.renew_button.setToolTip("Pause phone access and finish active tasks before renewing.")
    layout.addWidget(dialog.renew_button)


def refresh_maintenance(dialog: MobileSetup) -> None:
    if time.monotonic() >= dialog._certificate_check_at:
        dialog._certificate_check_at = time.monotonic() + CERTIFICATE_REFRESH_SECONDS
        try:
            dialog._certificate_status = dialog.bridge.identity.certificate_status()
            dialog._certificate_error = ""
        except PhoneIdentityError:
            dialog._certificate_status = None
            dialog._certificate_error = "The saved phone certificate needs attention. Check or reset pairing."
    status = dialog._certificate_status
    text = renewal_notice(status) if status and status.renewal_due else dialog._certificate_error
    dialog.certificate_notice.setText(text)
    dialog.certificate_notice.setVisible(bool(text))
    dialog.maintenance_notice.setText(dialog._maintenance_notice)
    dialog.maintenance_notice.setVisible(bool(dialog._maintenance_notice))
    dialog.rotate_button.setEnabled(dialog.bridge.running and not dialog.busy)
    dialog.renew_button.setEnabled(
        status is not None and not dialog.bridge.running and not dialog.busy and not dialog.bridge.is_busy()
    )


def rotate_credential(dialog: MobileSetup) -> None:
    if dialog.busy or not dialog.bridge.running:
        return
    if not _confirm(
        dialog,
        "Rotate phone credential?",
        "This revokes the old phone credential immediately. Scan the new QR on each phone. "
        "The laptop certificate stays the same, and active tasks continue.",
    ):
        return
    dialog.network = {}
    dialog.stopping = True

    def rotate() -> dict:
        dialog.bridge.rotate_credential()
        return {"ok": True}

    dialog._work("rotate", rotate)


def renew_certificate(dialog: MobileSetup) -> None:
    if dialog.busy or dialog.bridge.running or dialog.bridge.is_busy():
        return
    if not _confirm(
        dialog,
        "Renew phone certificate?",
        "This replaces the laptop certificate and phone credential. Existing phones will stop trusting "
        "the old connection. Scan the new QR on each phone; do not bypass a certificate warning.",
    ):
        return
    host, port = dialog.host.currentData(), dialog.port.value()
    dialog.network = {}
    dialog.stopping = True

    def renew() -> dict:
        dialog.bridge.renew_certificate(host, port)
        return {"ok": True}

    dialog._work("renew", renew)


def _confirm(dialog: MobileSetup, title: str, message: str) -> bool:
    return (
        QMessageBox.question(
            dialog,
            title,
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        == QMessageBox.StandardButton.Yes
    )


def completed_maintenance(dialog: MobileSetup, action: str) -> None:
    dialog._certificate_check_at = 0
    dialog._maintenance_notice = (
        "Phone credential rotated. Scan the new QR on each phone. The laptop certificate is unchanged."
        if action == "rotate"
        else "Phone certificate renewed. Scan the new QR on each phone to trust the new certificate."
    )
