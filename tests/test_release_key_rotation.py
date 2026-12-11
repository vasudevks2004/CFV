"""Exercise the offline proposal using only ephemeral signing identities."""

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.release_key_rotation import RotationError, RotationState, transition_payload, verify_transition


def public(private: Ed25519PrivateKey) -> bytes:
    return private.public_key().public_bytes_raw()


def signed(current: Ed25519PrivateKey, successor: Ed25519PrivateKey, generation: int) -> bytes:
    # Build independently of the implementation to pin the documented wire protocol.
    payload = (
        b"naadan.ai/desktop-release-key-rotation/v1\x00"
        + generation.to_bytes(8, "big")
        + public(current)
        + public(successor)
    )
    return payload + current.sign(payload) + successor.sign(payload)


def test_each_transition_needs_the_previous_trusted_generation() -> None:
    first, second, third = (Ed25519PrivateKey.generate() for _ in range(3))
    start = RotationState(public(first))
    one = signed(first, second, 1)
    assert transition_payload(start, public(second)) == one[:-128]
    accepted = verify_transition(start, one)
    assert accepted == RotationState(public(second), 1)
    two = signed(second, third, 2)
    assert verify_transition(accepted, two) == RotationState(public(third), 2)
    for state, wrong in [(accepted, one), (start, two), (accepted, signed(first, third, 2))]:
        with pytest.raises(RotationError):
            verify_transition(state, wrong)
    assert start == RotationState(public(first), 0)


def test_both_signatures_bind_the_complete_authorization_body() -> None:
    current, successor, other = (Ed25519PrivateKey.generate() for _ in range(3))
    state = RotationState(public(current))
    record = signed(current, successor, 1)
    body, old_signature, new_signature = record[:-128], record[-128:-64], record[-64:]
    different_body = signed(current, other, 1)[:-128]
    for invalid in (
        body + other.sign(body) + new_signature,
        body + old_signature + other.sign(body),
        body + new_signature + old_signature,
        body + current.sign(different_body) + new_signature,
        body + old_signature + successor.sign(different_body),
        different_body + old_signature + new_signature,
    ):
        with pytest.raises(RotationError, match="signature"):
            verify_transition(state, invalid)


def test_even_valid_signatures_do_not_authorize_other_domains_versions_or_generations() -> None:
    first, second = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    state = RotationState(public(first))
    body = signed(first, second, 1)[:-128]
    for invalid_body in (
        body.replace(b"desktop", b"android", 1),
        body.replace(b"/v1\x00", b"/v2\x00", 1),
        signed(first, second, 0)[:-128],
        signed(first, second, 2)[:-128],
    ):
        with pytest.raises(RotationError):
            verify_transition(state, invalid_body + first.sign(invalid_body) + second.sign(invalid_body))


def test_wire_length_is_exact() -> None:
    first, second = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    state = RotationState(public(first))
    record = signed(first, second, 1)
    for malformed in (b"", record[:-1], record + b"\x00", record + record):
        with pytest.raises(RotationError, match="length"):
            verify_transition(state, malformed)


def test_noop_and_exhausted_generation_cannot_advance() -> None:
    first, second = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    with pytest.raises(RotationError, match="differ"):
        verify_transition(RotationState(public(first)), signed(first, first, 1))
    exhausted = RotationState(public(first), 2**64 - 1)
    with pytest.raises(RotationError, match="exhausted"):
        verify_transition(exhausted, signed(first, second, 0))


@pytest.mark.parametrize("generation", [-1, 2**64, True])
def test_invalid_bootstrap_generation_is_rejected(generation: int) -> None:
    with pytest.raises(RotationError):
        RotationState(public(Ed25519PrivateKey.generate()), generation)


def test_only_raw_public_keys_are_accepted() -> None:
    first = public(Ed25519PrivateKey.generate())
    for malformed in (b"", first[:-1], first.hex().encode("ascii")):
        with pytest.raises(RotationError, match="32-byte"):
            RotationState(malformed)
        with pytest.raises(RotationError, match="32-byte"):
            transition_payload(RotationState(first), malformed)
