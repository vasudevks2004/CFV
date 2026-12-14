"""Offline reference format for a proposed desktop signing-key transition.

The two signers sign the exact bytes returned by transition_payload. The wire
record appends their Ed25519 signatures in predecessor, successor order. The
installed updater does not read this format. Keeping track of the trusted
generation and its durable storage is the responsibility of a future client.
"""

from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

_DOMAIN = b"naadan.ai/desktop-release-key-rotation/v1\x00"
_GENERATION_BYTES = 8
_MAX_GENERATION = (1 << (8 * _GENERATION_BYTES)) - 1
_KEY_BYTES = 32
_SIGNATURE_BYTES = 64
_GENERATION_END = len(_DOMAIN) + _GENERATION_BYTES
_PREDECESSOR_END = _GENERATION_END + _KEY_BYTES
_PAYLOAD_END = _PREDECESSOR_END + _KEY_BYTES
_FIRST_SIGNATURE_END = _PAYLOAD_END + _SIGNATURE_BYTES
_RECORD_BYTES = _FIRST_SIGNATURE_END + _SIGNATURE_BYTES


class RotationError(ValueError):
    """The supplied state or proposed transition is invalid."""


def _check_public_key(key: bytes) -> None:
    if not isinstance(key, bytes) or len(key) != _KEY_BYTES:
        raise RotationError("Expected a raw 32-byte Ed25519 public key.")


@dataclass(frozen=True, slots=True)
class RotationState:
    """A caller-supplied trust anchor. Bootstrap from an independently trusted key."""

    public_key: bytes
    generation: int = 0

    def __post_init__(self) -> None:
        _check_public_key(self.public_key)
        if type(self.generation) is not int or not 0 <= self.generation <= _MAX_GENERATION:
            raise RotationError("The key generation must be an unsigned 64-bit integer.")


def transition_payload(current: RotationState, successor: bytes) -> bytes:
    """Build the canonical, domain-separated message for independent offline signing."""
    _check_public_key(successor)
    if current.public_key == successor:
        raise RotationError("The successor must differ from the current signing key.")
    if current.generation == _MAX_GENERATION:
        raise RotationError("The signing-key generation is exhausted.")
    generation = (current.generation + 1).to_bytes(_GENERATION_BYTES, "big")
    return _DOMAIN + generation + current.public_key + successor


def verify_transition(current: RotationState, record: bytes) -> RotationState:
    """Validate one contiguous transition without mutating state or touching files."""
    if not isinstance(record, bytes) or len(record) != _RECORD_BYTES:
        raise RotationError("Invalid signing-key transition length.")
    successor = record[_PREDECESSOR_END:_PAYLOAD_END]
    payload = transition_payload(current, successor)
    if record[:_PAYLOAD_END] != payload:
        raise RotationError("Unexpected transition domain, generation or predecessor.")
    try:
        Ed25519PublicKey.from_public_bytes(current.public_key).verify(
            record[_PAYLOAD_END:_FIRST_SIGNATURE_END], payload
        )
        Ed25519PublicKey.from_public_bytes(successor).verify(record[_FIRST_SIGNATURE_END:], payload)
    except InvalidSignature as error:
        raise RotationError("Invalid signing-key transition signature.") from error
    return RotationState(successor, current.generation + 1)
