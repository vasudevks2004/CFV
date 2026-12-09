"""Desktop-only credential lifecycle. No network route can invoke these actions."""

from __future__ import annotations

import base64
import json
from typing import TYPE_CHECKING

from local_foundry.phone_models import MAX_TCP_PORT, ConnectionInfo

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge


def connection_info(url: str, token: str, fingerprint: str) -> ConnectionInfo:
    payload = {"version": 1, "url": url, "token": token, "fingerprint": fingerprint}
    encoded = (
        base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    )
    return ConnectionInfo(url, "NAADAN1:" + encoded, fingerprint)


def rotate(self: MobileBridge) -> ConnectionInfo:
    with self._lock:
        if not self.running or self.info is None:
            raise RuntimeError("Enable phone access before rotating the phone credential.")
        _, fingerprint, token = self.identity.rotate_credential()
        info = connection_info(self.info.url, token, fingerprint)
        self._token = token
        self._credential_generation += 1
        self.info = info
        self.last_seen = None
    self.audit.record("credential_rotated", 200)
    self.changed()
    return info


def renew(self: MobileBridge, host: str, port: int) -> ConnectionInfo:
    # Validate listener input before touching the durable identity.
    host = self.identity._host(host)
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= MAX_TCP_PORT:
        raise ValueError("Choose a valid phone API port.")
    with self._lock:
        if self.running or self.is_busy() or self.desktop_busy():
            raise RuntimeError(
                "Pause phone access and finish or stop active work before renewing its certificate."
            )
        self.identity.renew_certificate(host)
        self.last_seen = None
    info = self.start(host, port)
    self.audit.record("certificate_renewed", 200)
    self.changed()
    return info
