"""Real DPAPI and TLS-material checks in temporary folders only."""

import base64
import json
import os
import ssl

import pytest

from local_foundry.mobile_identity import PhoneIdentity, PhoneIdentityError


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_windows_identity_survives_new_helper_instances_without_plaintext_secrets(tmp_path):
    folder = tmp_path / "phone"
    context, fingerprint, token = PhoneIdentity(folder).load_or_create("192.168.1.39")
    other_context, other_fingerprint, other_token = PhoneIdentity(folder).load_or_create("192.168.1.39")
    assert isinstance(context, ssl.SSLContext)
    assert isinstance(other_context, ssl.SSLContext)
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert (other_fingerprint, other_token) == (fingerprint, token)
    assert len(token) == 43 and len(fingerprint) == 64
    assert b"ENCRYPTED PRIVATE KEY" in (folder / "key.pem").read_bytes()
    for path in folder.iterdir():
        assert token.encode() not in path.read_bytes()
    assert {path.name for path in folder.iterdir()} == {"identity.dpapi", "cert.pem", "key.pem"}


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_host_change_retains_device_identity_and_explicit_reset_rotates_it(tmp_path):
    helper = PhoneIdentity(tmp_path)
    _, first_pin, first_token = helper.load_or_create("192.168.1.39")
    _, next_pin, next_token = helper.load_or_create("192.168.1.40")
    assert first_pin == next_pin and first_token == next_token
    assert PhoneIdentity(tmp_path).load_or_create("10.23.4.5")[1:] == (first_pin, first_token)
    helper.reset()
    assert list(tmp_path.iterdir()) == []
    _, reset_pin, reset_token = helper.load_or_create("192.168.1.40")
    assert reset_pin != next_pin and reset_token != next_token


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_v1_protected_record_migrates_without_replacing_phone_trust(tmp_path):
    from dataclasses import replace

    helper = PhoneIdentity(tmp_path)
    record = replace(helper._create("192.168.1.39"), version=1)
    pin = helper._validate(record)
    (tmp_path / "identity.dpapi").write_bytes(helper._protect(helper._encode(record)))
    assert PhoneIdentity(tmp_path).load_or_create("192.168.24.143")[1:] == (pin, record.token)
    migrated = helper._decode(helper._unprotect((tmp_path / "identity.dpapi").read_bytes()))
    assert migrated.version == 2
    assert migrated.host == "192.168.1.39"
    assert helper._validate(migrated) == pin


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_protected_record_tampering_requires_reset_without_silent_trust_replacement(tmp_path):
    helper = PhoneIdentity(tmp_path)
    _, _, token = helper.load_or_create("127.0.0.1")
    vault = tmp_path / "identity.dpapi"
    broken = bytearray(vault.read_bytes())
    broken[len(broken) // 2] ^= 1
    vault.write_bytes(broken)
    with pytest.raises(PhoneIdentityError, match="could not be unlocked") as error:
        PhoneIdentity(tmp_path).load_or_create("127.0.0.1")
    assert token not in str(error.value)
    assert vault.read_bytes() == broken
    helper.reset()
    assert PhoneIdentity(tmp_path).load_or_create("127.0.0.1")[2] != token


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_pem_projection_recovery_preserves_pin_and_token_after_interrupted_write(tmp_path):
    _, fingerprint, token = PhoneIdentity(tmp_path).load_or_create("127.0.0.1")
    (tmp_path / "cert.pem").unlink()
    (tmp_path / "key.pem").write_bytes(b"incomplete write")
    _, recovered_pin, recovered_token = PhoneIdentity(tmp_path).load_or_create("127.0.0.1")
    assert (recovered_pin, recovered_token) == (fingerprint, token)
    assert b"ENCRYPTED PRIVATE KEY" in (tmp_path / "key.pem").read_bytes()


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_valid_looking_corruption_in_unprotected_data_fails_application_integrity_check(
    tmp_path, monkeypatch
):
    _, _, token = PhoneIdentity(tmp_path).load_or_create("127.0.0.1")
    original = PhoneIdentity._unprotect

    def corrupted(data):
        envelope = json.loads(original(data))
        record = json.loads(base64.b64decode(envelope["record"]))
        record["token"] = ("A" if token[0] != "A" else "B") + token[1:]
        envelope["record"] = base64.b64encode(json.dumps(record).encode()).decode()
        return json.dumps(envelope).encode()

    monkeypatch.setattr(PhoneIdentity, "_unprotect", staticmethod(corrupted))
    with pytest.raises(PhoneIdentityError, match="could not be unlocked"):
        PhoneIdentity(tmp_path).load_or_create("127.0.0.1")


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI")
def test_existing_v1_pems_migrate_once_then_stay_stable(tmp_path):
    (tmp_path / "cert.pem").write_bytes(b"old certificate")
    (tmp_path / "key.pem").write_bytes(b"old key without recoverable password")
    _, fingerprint, token = PhoneIdentity(tmp_path).load_or_create("127.0.0.1")
    assert (tmp_path / "identity.dpapi").exists()
    assert PhoneIdentity(tmp_path).load_or_create("127.0.0.1")[1:] == (fingerprint, token)


def test_non_windows_fallback_is_memory_only_and_never_writes_a_master_secret(tmp_path, monkeypatch):
    monkeypatch.setattr(PhoneIdentity, "_windows", staticmethod(lambda: False))
    helper = PhoneIdentity(tmp_path)
    _, first_pin, first_token = helper.load_or_create("127.0.0.1")
    assert helper.load_or_create("127.0.0.1")[1:] == (first_pin, first_token)
    assert not (tmp_path / "identity.dpapi").exists()
    assert {path.name for path in tmp_path.iterdir()} == {"cert.pem", "key.pem"}
    assert first_token.encode() not in (tmp_path / "key.pem").read_bytes()
    assert PhoneIdentity(tmp_path).load_or_create("127.0.0.1")[1:] != (first_pin, first_token)
    helper.reset()
    assert list(tmp_path.iterdir()) == []


# Test exercises all-interface address handling; this is not a listener configuration.
@pytest.mark.parametrize("host", ["0.0.0.0", "8.8.8.8", "example.com", "::1", "224.0.0.1"])  # noqa: S104
def test_identity_refuses_public_or_ambiguous_addresses_without_writing_files(tmp_path, host):
    with pytest.raises(ValueError):
        PhoneIdentity(tmp_path).load_or_create(host)
    assert list(tmp_path.iterdir()) == []
