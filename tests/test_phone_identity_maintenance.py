"""Credential/certificate migration only touches temporary phone identities."""

import os
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from local_foundry.mobile_identity import PhoneIdentity, PhoneIdentityError


def _record(identity):
    if identity._windows():
        return identity._decode(identity._unprotect((identity.folder / "identity.dpapi").read_bytes()))
    return identity._memory


def _files(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_rotating_credential_keeps_certificate_key_password_and_fingerprint(tmp_path):
    identity = PhoneIdentity(tmp_path)
    _, pin, old_token = identity.load_or_create("127.0.0.1")
    before = _record(identity)
    projections = {name: (tmp_path / name).read_bytes() for name in ("cert.pem", "key.pem")}
    context, new_pin, new_token = identity.rotate_credential()
    after = _record(identity)
    assert new_token != old_token and len(new_token) == 43
    assert new_pin == pin
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert (after.certificate, after.key, after.password, after.host) == (
        before.certificate,
        before.key,
        before.password,
        before.host,
    )
    assert {name: (tmp_path / name).read_bytes() for name in projections} == projections
    assert identity.load_or_create("192.168.23.4")[1:] == (pin, new_token)
    if os.name == "nt":
        assert PhoneIdentity(tmp_path).load_or_create("10.23.4.5")[1:] == (pin, new_token)
    assert all(new_token.encode() not in data for data in _files(tmp_path).values())


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
@pytest.mark.parametrize("action", ["rotate", "renew"])
def test_failed_protected_commit_keeps_saved_pairing_recoverable(tmp_path, monkeypatch, action):
    identity = PhoneIdentity(tmp_path)
    _, pin, token = identity.load_or_create("127.0.0.1")
    original = identity._atomic
    before = (tmp_path / "identity.dpapi").read_bytes()

    def fail_commit(name, data):
        if name == "identity.dpapi":
            raise OSError("fixture-sensitive-data")
        original(name, data)

    monkeypatch.setattr(identity, "_atomic", fail_commit)
    with pytest.raises(PhoneIdentityError) as error:
        if action == "rotate":
            identity.rotate_credential()
        else:
            identity.renew_certificate("127.0.0.1")
    assert token not in str(error.value) and "fixture-sensitive-data" not in str(error.value)
    assert (tmp_path / "identity.dpapi").read_bytes() == before
    assert PhoneIdentity(tmp_path).load_or_create("127.0.0.1")[1:] == (pin, token)


def test_projection_failure_does_not_commit_a_new_credential(tmp_path, monkeypatch):
    identity = PhoneIdentity(tmp_path)
    _, pin, token = identity.load_or_create("127.0.0.1")
    before = _files(tmp_path)

    def fail_projection(name, data):
        raise OSError("fixture-sensitive-data")

    monkeypatch.setattr(identity, "_atomic", fail_projection)
    with pytest.raises(PhoneIdentityError, match="could not be rotated"):
        identity.rotate_credential()
    assert _files(tmp_path) == before
    assert _record(identity).token == token
    assert identity.certificate_status().fingerprint == pin


def test_certificate_warning_starts_at_exactly_thirty_days_without_writes(tmp_path):
    identity = PhoneIdentity(tmp_path)
    identity.load_or_create("127.0.0.1")
    expires = identity.certificate_status().expires_at
    before = _files(tmp_path)
    early = identity.certificate_status(expires - timedelta(days=30, microseconds=1))
    due = identity.certificate_status(expires - timedelta(days=30))
    expired = identity.certificate_status(expires)
    assert not early.renewal_due and early.days_remaining == 31
    assert due.renewal_due and not due.expired and due.days_remaining == 30
    assert expired.renewal_due and expired.expired and expired.days_remaining == 0
    assert _files(tmp_path) == before


def test_expired_identity_requires_explicit_renewal_and_new_phone_pin(tmp_path, monkeypatch):
    import local_foundry.mobile_identity as module

    class Past(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(UTC) - timedelta(days=366)

    identity = PhoneIdentity(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(module, "datetime", Past)
        record = identity._create("127.0.0.1")
    if identity._windows():
        identity._atomic("identity.dpapi", identity._protect(identity._encode(record)))
    else:
        identity._memory = record
    old_status = identity.certificate_status()
    assert old_status.expired
    with pytest.raises(PhoneIdentityError, match="expired"):
        identity.load_or_create("127.0.0.1")
    with pytest.raises(PhoneIdentityError, match="expired"):
        identity.rotate_credential()
    context, new_pin, new_token = identity.renew_certificate("127.0.0.1")
    assert new_pin != old_status.fingerprint and new_token != record.token
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert not identity.certificate_status().renewal_due
    assert identity.load_or_create("127.0.0.1")[1:] == (new_pin, new_token)


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
@pytest.mark.parametrize("action", ["status", "rotate", "renew"])
def test_identity_maintenance_never_replaces_corrupted_protected_material(tmp_path, action):
    identity = PhoneIdentity(tmp_path)
    identity.load_or_create("127.0.0.1")
    vault = tmp_path / "identity.dpapi"
    data = bytearray(vault.read_bytes())
    data[len(data) // 2] ^= 1
    vault.write_bytes(data)
    before = _files(tmp_path)
    with pytest.raises(PhoneIdentityError):
        if action == "status":
            identity.certificate_status()
        elif action == "rotate":
            identity.rotate_credential()
        else:
            identity.renew_certificate("127.0.0.1")
    assert _files(tmp_path) == before


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_concurrent_rotations_preserve_one_complete_protected_record(tmp_path):
    identity = PhoneIdentity(tmp_path)
    _, pin, original = identity.load_or_create("127.0.0.1")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: PhoneIdentity(tmp_path).rotate_credential(), range(2)))
    assert all(result[1] == pin for result in results)
    tokens = {result[2] for result in results}
    assert len(tokens) == 2 and original not in tokens
    assert PhoneIdentity(tmp_path).load_or_create("127.0.0.1")[2] in tokens


def test_missing_identity_status_is_read_only_and_maintenance_requires_pairing(tmp_path):
    identity = PhoneIdentity(tmp_path)
    assert identity.certificate_status() is None
    for operation in (identity.rotate_credential, lambda: identity.renew_certificate("127.0.0.1")):
        with pytest.raises(PhoneIdentityError, match="Prepare a phone connection"):
            operation()
    assert list(tmp_path.iterdir()) == []
