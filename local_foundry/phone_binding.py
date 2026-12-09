from __future__ import annotations

import base64
import hmac
import ipaddress
import json
from threading import Thread, current_thread
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

from local_foundry.cancellation_worker import start as cancel_async
from local_foundry.phone_http import _Server
from local_foundry.phone_models import (
    DEFAULT_HTTPS_PORT,
    MAX_TCP_PORT,
    SOCKET_TIMEOUT,
    STOP_TIMEOUT,
    ConnectionInfo,
)


def start(self: MobileBridge, host: str, port: int = 8765) -> ConnectionInfo:
    try:
        address = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        raise ValueError("Choose a numeric local IPv4 address for phone access.") from None
    if (
        not (address.is_private or address.is_loopback)
        or address.is_unspecified
        or address.is_multicast
        or address.is_reserved
    ):
        raise ValueError("Phone access must bind to a private or loopback IPv4 address.")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= MAX_TCP_PORT:
        raise ValueError("Choose a valid phone API port.")
    with self._lock:
        if self.running or self.is_busy():
            raise RuntimeError("Stop the existing phone connection before enabling another one.")
        self.store.recover_interrupted(phone_only=True)
        context, fingerprint, token = self.identity.load_or_create(str(address))
        server = _Server((str(address), port), self, context)
        actual_port = server.server_address[1]
        self._token = token
        self._jobs.clear()
        self._requests.clear()
        self._allowed_hosts = {f"{address}:{actual_port}"}
        if actual_port == DEFAULT_HTTPS_PORT:
            self._allowed_hosts.add(str(address))
        url = f"https://{address}:{actual_port}"
        payload = {"version": 1, "url": url, "token": self._token, "fingerprint": fingerprint}
        encoded = (
            base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        )
        self.info = ConnectionInfo(url, "NAADAN1:" + encoded, fingerprint)
        self._server = server
        self._server_thread = Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.1},
            name="naadan-phone-api",
            daemon=True,
        )
        self._server_thread.start()
        return self.info


def rebind(self: MobileBridge, host: str) -> ConnectionInfo:
    address = ipaddress.IPv4Address(host)
    if (
        not address.is_private
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
        or address.is_multicast
    ):
        raise ValueError("Choose an active private Wi-Fi address.")
    with self._lock:
        if not self.info or not self._server:
            raise RuntimeError("Enable phone access before reconnecting it.")
        port = int(self.info.url.rsplit(":", 1)[1])
        url = f"https://{address}:{port}"
        if url == self.info.url:
            return self.info
        context, fingerprint, token = self.identity.load_or_create(str(address))
        if not hmac.compare_digest(token, self._token):
            raise RuntimeError("The pairing identity changed. Pause phone access and pair again.")
        replacement = _Server((str(address), port), self, context)
        previous, previous_thread = self._server, self._server_thread
        previous_hosts = set(self._allowed_hosts)
        self._allowed_hosts.add(f"{address}:{port}")
        payload = {"version": 1, "url": url, "token": token, "fingerprint": fingerprint}
        encoded = (
            base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        )
        self.info = ConnectionInfo(url, "NAADAN1:" + encoded, fingerprint)
        self._server = replacement
        self._server_thread = Thread(
            target=replacement.serve_forever,
            kwargs={"poll_interval": 0.1},
            name="naadan-phone-api",
            daemon=True,
        )
        self._server_thread.start()
    try:
        previous.shutdown()
        previous.server_close()
        if previous_thread:
            previous_thread.join(timeout=STOP_TIMEOUT)
    finally:
        with self._lock:
            self._allowed_hosts.difference_update(previous_hosts - {f"{address}:{port}"})
    self.changed()
    return self.info


def stop(self: MobileBridge) -> None:
    with self._lock:
        self._token = ""
        self.info = None
        self._allowed_hosts.clear()
        server, server_thread = self._server, self._server_thread
        self._server = None
        self._server_thread = None
        jobs = list(self._jobs.values())
    for job in jobs:
        if job.thread and job.thread.is_alive():
            cancel_async(job.cancel, self.indicator, name="naadan-phone-close")
    if server is not None:
        server.shutdown()
        server.server_close()
    if server_thread is not None and server_thread is not current_thread():
        server_thread.join(timeout=SOCKET_TIMEOUT + 1)
    for job in jobs:
        if job.thread is not None and job.thread is not current_thread():
            job.thread.join(timeout=STOP_TIMEOUT)
    if any(job.thread and job.thread.is_alive() for job in jobs):
        raise RuntimeError("A phone response is still stopping. Keep naadan.ai open and try again shortly.")
    self.indicator("OFFLINE · local processing")
