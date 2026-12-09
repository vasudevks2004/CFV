"""A stable phone identity protected by the current Windows user's DPAPI key.

The protected record is the atomic source of truth. PEM files are projections
for Python's TLS loader and can be recovered after an interrupted write.
Other operating systems keep the record only in this helper's memory.
"""

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import ssl
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import RLock
from typing import cast

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.x509 import ExtensionNotFound

from local_foundry.branding import APP_NAME
from local_foundry.windows_errors import PROTECTED_DATA_ERRORS, WINDOWS_ERRORS

MAX_CERTIFICATE_BYTES = 8192
MAX_PRIVATE_KEY_BYTES = 16384
IDENTITY_ERRORS: tuple[type[Exception], ...] = (
    *PROTECTED_DATA_ERRORS,
    UnsupportedAlgorithm,
    ExtensionNotFound,
)

_ENTROPY = b"naadan.ai.mobile.identity.v1"
_MAX_RECORD_BYTES = 65536


class PhoneIdentityError(RuntimeError):
    """Safe actionable error; never includes the saved credentials or file data."""


@dataclass(frozen=True)
class _Record:
    host: str
    token: str = field(repr=False)
    password: bytes = field(repr=False)
    certificate: bytes = field(repr=False)
    key: bytes = field(repr=False)
    version: int = 2


class PhoneIdentity:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self._memory: _Record | None = None
        self._lock = RLock()

    @staticmethod
    def _windows() -> bool:
        return os.name == "nt"

    @staticmethod
    def _host(value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("Choose this laptop's local IPv4 address.")
        try:
            address = ipaddress.IPv4Address(value)
        except (ipaddress.AddressValueError, TypeError):
            raise ValueError("Choose this laptop's local IPv4 address.") from None
        if (
            not (address.is_private or address.is_loopback)
            or address.is_unspecified
            or address.is_reserved
            or address.is_multicast
        ):
            raise ValueError("Phone pairing requires a private or loopback IPv4 address.")
        return str(address)

    @contextmanager
    def _guard(self) -> Iterator[None]:
        with self._lock:
            if not self._windows():
                yield
                return
            import win32event

            name = hashlib.sha256(str(self.folder.resolve()).casefold().encode()).hexdigest()
            handle = win32event.CreateMutex(None, False, "Local\\naadan-phone-identity-" + name)
            acquired = False
            try:
                result = win32event.WaitForSingleObject(handle, 5000)
                acquired = result in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED)
                if not acquired:
                    raise PhoneIdentityError(
                        "Another naadan.ai window is setting up phone access. Try again shortly."
                    )
                yield
            finally:
                if acquired:
                    win32event.ReleaseMutex(handle)
                handle.Close()

    @staticmethod
    def _protect(data: bytes) -> bytes:
        import win32crypt

        return cast(
            bytes, win32crypt.CryptProtectData(data, "naadan.ai phone identity", _ENTROPY, None, None, 1)
        )

    @staticmethod
    def _unprotect(data: bytes) -> bytes:
        import win32crypt

        return cast(bytes, win32crypt.CryptUnprotectData(data, _ENTROPY, None, None, 1)[1])

    def _atomic(self, name: str, data: bytes) -> None:
        target = self.folder / name
        if target.is_file() and target.stat().st_size == len(data) and target.read_bytes() == data:
            return
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=".phone-identity-", dir=self.folder, delete=False
            ) as output:
                temporary = Path(output.name)
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            temporary.chmod(0o600)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _encode(record: _Record) -> bytes:
        payload = json.dumps(
            {
                "version": record.version,
                "host": record.host,
                "token": record.token,
                "password": record.password.decode("ascii"),
                "certificate": base64.b64encode(record.certificate).decode("ascii"),
                "key": base64.b64encode(record.key).decode("ascii"),
            },
            separators=(",", ":"),
        ).encode("utf-8")
        return json.dumps(
            {
                "record": base64.b64encode(payload).decode("ascii"),
                "sha256": hashlib.sha256(payload).hexdigest(),
            },
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def _decode(cls, data: bytes) -> _Record:
        envelope = json.loads(data)
        if (
            not isinstance(envelope, dict)
            or set(envelope) != {"record", "sha256"}
            or not isinstance(envelope["record"], str)
            or not isinstance(envelope["sha256"], str)
        ):
            raise ValueError("Invalid phone identity envelope")
        payload = base64.b64decode(envelope["record"], validate=True)
        if not hmac.compare_digest(hashlib.sha256(payload).hexdigest(), envelope["sha256"]):
            raise ValueError("Phone identity integrity mismatch")
        value = json.loads(payload)
        if (
            not isinstance(value, dict)
            or set(value) != {"version", "host", "token", "password", "certificate", "key"}
            or type(value["version"]) is not int
            or value["version"] not in (1, 2)
            or not all(
                isinstance(value[key], str) for key in ("host", "token", "password", "certificate", "key")
            )
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", value["token"])
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", value["password"])
        ):
            raise ValueError("Invalid phone identity record")
        host = cls._host(value["host"])
        certificate = base64.b64decode(value["certificate"], validate=True)
        key = base64.b64decode(value["key"], validate=True)
        if (
            not certificate
            or len(certificate) > MAX_CERTIFICATE_BYTES
            or not key
            or len(key) > MAX_PRIVATE_KEY_BYTES
        ):
            raise ValueError("Invalid phone identity material")
        return _Record(
            host, value["token"], value["password"].encode("ascii"), certificate, key, value["version"]
        )

    @staticmethod
    def _create(host: str) -> _Record:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, APP_NAME + " phone connection")])
        now = datetime.now(UTC)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.IPv4Address(host))]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(key, hashes.SHA256())
        )
        password = secrets.token_urlsafe(32).encode("ascii")
        return _Record(
            host,
            secrets.token_urlsafe(32),
            password,
            certificate.public_bytes(serialization.Encoding.PEM),
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(password),
            ),
        )

    @staticmethod
    def _validate(record: _Record) -> str:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization

        certificate = x509.load_pem_x509_certificate(record.certificate)
        now = datetime.now(UTC)
        if not certificate.not_valid_before_utc <= now < certificate.not_valid_after_utc:
            raise PhoneIdentityError(
                "The saved phone connection has expired. Reset phone pairing on this laptop."
            )
        hosts = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        if ipaddress.IPv4Address(record.host) not in hosts.get_values_for_type(x509.IPAddress):
            raise ValueError("Phone identity address mismatch")
        key = serialization.load_pem_private_key(record.key, record.password)
        expected = certificate.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        actual = key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        if actual != expected:
            raise ValueError("Phone identity key mismatch")
        return certificate.fingerprint(hashes.SHA256()).hex()

    def load_or_create(self, host: str) -> tuple[ssl.SSLContext, str, str]:
        host = self._host(host)
        try:
            with self._guard():
                self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                vault = self.folder / "identity.dpapi"
                record = self._memory
                if self._windows() and vault.exists():
                    if not 0 < vault.stat().st_size <= _MAX_RECORD_BYTES:
                        raise ValueError("Invalid protected record size")
                    record = self._decode(self._unprotect(vault.read_bytes()))
                    self._validate(record)
                elif not self._windows() and vault.exists():
                    raise PhoneIdentityError(
                        "This saved pairing belongs to a Windows account. Reset phone "
                        "pairing on this computer."
                    )
                if record is None:
                    record = self._create(host)
                    if self._windows():
                        self._atomic("identity.dpapi", self._protect(self._encode(record)))
                    else:
                        self._memory = record
                elif record.version == 1:
                    # A v1 certificate remains the trusted device identity. Its
                    # original SAN is metadata, not a reason to rotate trust
                    # when DHCP assigns a different private address.
                    record = replace(record, version=2)
                    if self._windows():
                        self._atomic("identity.dpapi", self._protect(self._encode(record)))
                    else:
                        self._memory = record
                fingerprint = self._validate(record)
                self._atomic("cert.pem", record.certificate)
                self._atomic("key.pem", record.key)
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                context.load_cert_chain(
                    self.folder / "cert.pem", self.folder / "key.pem", password=record.password
                )
                return context, fingerprint, record.token
        except PhoneIdentityError:
            raise
        except IDENTITY_ERRORS:
            raise PhoneIdentityError(
                "The saved phone connection could not be unlocked. Reset phone pairing on this laptop."
            ) from None

    def reset(self) -> None:
        try:
            with self._guard():
                self._memory = None
                for name in ("identity.dpapi", "cert.pem", "key.pem"):
                    (self.folder / name).unlink(missing_ok=True)
        except PhoneIdentityError:
            raise
        except WINDOWS_ERRORS:
            raise PhoneIdentityError(
                "Phone pairing could not be reset. Close other naadan.ai windows and try again."
            ) from None
