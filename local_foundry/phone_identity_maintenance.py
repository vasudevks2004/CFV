"""Explicit phone trust maintenance; the protected record stays authoritative."""

from __future__ import annotations

import math
import secrets
import ssl
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from cryptography import x509

from local_foundry.mobile_identity import (
    _MAX_RECORD_BYTES,
    IDENTITY_ERRORS,
    PhoneIdentity,
    PhoneIdentityError,
    _Record,
)

RENEWAL_WARNING_DAYS = 30
SECONDS_PER_DAY = 86400


@dataclass(frozen=True)
class CertificateStatus:
    fingerprint: str
    expires_at: datetime
    days_remaining: int
    renewal_due: bool
    expired: bool


def renewal_notice(status: CertificateStatus) -> str:
    if status.expired:
        return "Phone certificate expired. Pause phone access, renew the certificate, then scan the new QR."
    return (
        f"Phone certificate expires in {status.days_remaining} days. "
        "Pause phone access and renew it, then scan the new QR. "
        "Rotating the credential alone does not extend certificate validity."
    )


def _read(identity: PhoneIdentity) -> _Record | None:
    vault = identity.folder / "identity.dpapi"
    record = identity._memory
    if identity._windows() and vault.exists():
        if not 0 < vault.stat().st_size <= _MAX_RECORD_BYTES:
            raise ValueError("Invalid protected record size")
        record = identity._decode(identity._unprotect(vault.read_bytes()))
    elif not identity._windows() and vault.exists():
        raise PhoneIdentityError(
            "This saved pairing belongs to a Windows account. Reset phone pairing on this computer."
        )
    return record


def _persist(identity: PhoneIdentity, record: _Record) -> None:
    if identity._windows():
        identity._atomic("identity.dpapi", identity._protect(identity._encode(record)))
    else:
        identity._memory = record


def _context(identity: PhoneIdentity, record: _Record) -> tuple[ssl.SSLContext, str]:
    fingerprint = identity._validate(record)
    identity._atomic("cert.pem", record.certificate)
    identity._atomic("key.pem", record.key)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(
        identity.folder / "cert.pem", identity.folder / "key.pem", password=record.password
    )
    return context, fingerprint


def load_or_create(identity: PhoneIdentity, host: str) -> tuple[ssl.SSLContext, str, str]:
    host = identity._host(host)
    try:
        with identity._guard():
            identity.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            record = _read(identity)
            if record is None:
                record = identity._create(host)
                _persist(identity, record)
            else:
                identity._validate(record)
                if record.version == 1:
                    # DHCP changes are not a reason to replace the paired phone's pin.
                    record = replace(record, version=2)
                    _persist(identity, record)
            context, fingerprint = _context(identity, record)
            return context, fingerprint, record.token
    except PhoneIdentityError:
        raise
    except IDENTITY_ERRORS:
        raise PhoneIdentityError(
            "The saved phone connection could not be unlocked. Reset phone pairing on this laptop."
        ) from None


def certificate_status(identity: PhoneIdentity, now: datetime | None = None) -> CertificateStatus | None:
    try:
        with identity._guard():
            record = _read(identity)
            if record is None:
                return None
            fingerprint = identity._validate(record, check_validity=False)
            certificate = x509.load_pem_x509_certificate(record.certificate)
            current = datetime.now(UTC) if now is None else now
            if current.tzinfo is None:
                raise ValueError("Certificate checks require an aware time")
            expires = certificate.not_valid_after_utc
            remaining = expires - current
            return CertificateStatus(
                fingerprint,
                expires,
                math.ceil(remaining.total_seconds() / SECONDS_PER_DAY),
                remaining <= timedelta(days=RENEWAL_WARNING_DAYS),
                current >= expires,
            )
    except PhoneIdentityError:
        raise
    except IDENTITY_ERRORS:
        raise PhoneIdentityError(
            "The saved phone certificate could not be checked. Open Connect phone."
        ) from None


def rotate_credential(identity: PhoneIdentity) -> tuple[ssl.SSLContext, str, str]:
    try:
        with identity._guard():
            record = _read(identity)
            if record is None:
                raise PhoneIdentityError("Prepare a phone connection before rotating its credential.")
            context, fingerprint = _context(identity, record)
            replacement = replace(record, token=secrets.token_urlsafe(32), version=2)
            # Build/load the existing TLS projection before the only credential commit.
            _persist(identity, replacement)
            return context, fingerprint, replacement.token
    except PhoneIdentityError:
        raise
    except IDENTITY_ERRORS:
        raise PhoneIdentityError(
            "The phone credential could not be rotated. Try again from Connect phone."
        ) from None


def renew_certificate(identity: PhoneIdentity, host: str) -> tuple[ssl.SSLContext, str, str]:
    host = identity._host(host)
    try:
        with identity._guard():
            record = _read(identity)
            if record is None:
                raise PhoneIdentityError("Prepare a phone connection before renewing its certificate.")
            # Expiry alone may be repaired; corruption must never silently replace trust.
            identity._validate(record, check_validity=False)
            replacement = identity._create(host)
            context, fingerprint = _context(identity, replacement)
            _persist(identity, replacement)
            return context, fingerprint, replacement.token
    except PhoneIdentityError:
        raise
    except IDENTITY_ERRORS:
        raise PhoneIdentityError(
            "The phone certificate could not be renewed. Try again from Connect phone."
        ) from None
