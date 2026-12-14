"""LAN selection and exact-certificate checks for a moving paired laptop.

Discovery never advertises a bearer token. Android probes only the paired TCP
port on its own Wi-Fi subnet and authenticates the existing TLS pin before it
sends a token or saves a changed address. No extra listener or UDP port exists.
"""

import hashlib
import hmac
import ipaddress
import json
import re
import ssl
from dataclasses import dataclass
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtNetwork import QNetworkInterface

from local_foundry.diagnostics import log_expected

MAX_TCP_PORT = 65535
HTTP_OK_STATUS = 200
MAX_DISCOVERY_RESPONSE_BYTES = 8192


@dataclass(frozen=True)
class LanAddress:
    address: str
    prefix: int
    interface: str
    wifi: bool
    virtual: bool


def lan_addresses() -> list[LanAddress]:
    """Return active private IPv4 interfaces, preferring ordinary Wi-Fi."""
    choices: list[LanAddress] = []
    seen: set[str] = set()
    for interface in QNetworkInterface.allInterfaces():
        flags = interface.flags()
        if (
            not flags & QNetworkInterface.InterfaceFlag.IsUp
            or not flags & QNetworkInterface.InterfaceFlag.IsRunning
            or flags & QNetworkInterface.InterfaceFlag.IsLoopBack
        ):
            continue
        name = interface.humanReadableName()
        wifi = interface.type() == QNetworkInterface.InterfaceType.Ieee80211 or any(
            word in name.casefold() for word in ("wi-fi", "wifi", "wireless", "wlan")
        )
        virtual = any(
            word in name.casefold() for word in ("vethernet", "virtual", "wsl", "docker", "vpn", "loopback")
        )
        for entry in interface.addressEntries():
            try:
                address = ipaddress.IPv4Address(entry.ip().toString())
            except ipaddress.AddressValueError as exc:
                log_expected("phone.non_ipv4_interface", exc)
                continue
            if (
                not address.is_private
                or address.is_loopback
                or address.is_link_local
                or address.is_reserved
                or address.is_unspecified
                or address.is_multicast
                or str(address) in seen
            ):
                continue
            seen.add(str(address))
            choices.append(LanAddress(str(address), entry.prefixLength(), name, wifi, virtual))
    return sorted(choices, key=lambda item: (item.virtual, not item.wifi, item.interface, item.address))


def preferred_address(previous: str | None = None) -> str | None:
    """Keep an active ordinary interface; otherwise prefer the current Wi-Fi."""
    choices = lan_addresses()
    ordinary = [item for item in choices if not item.virtual]
    if not ordinary:
        return None
    if previous and any(item.address == previous for item in ordinary):
        return previous
    return ordinary[0].address


def _status_target(url: str, token: str, fingerprint: str) -> tuple[ipaddress.IPv4Address, int]:
    parts = urlsplit(url)
    try:
        address = ipaddress.IPv4Address(parts.hostname or "")
        port = parts.port
    except (ValueError, ipaddress.AddressValueError):
        raise ValueError("Choose this laptop's private HTTPS address.") from None
    if (
        parts.scheme != "https"
        or not address.is_private
        or address.is_unspecified
        or address.is_multicast
        or address.is_reserved
        or parts.username
        or parts.password
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or port is None
        or not 1 <= port <= MAX_TCP_PORT
        or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
    ):
        raise ValueError("Choose this laptop's private HTTPS address.")
    return address, port


def pinned_status(url: str, token: str, fingerprint: str, certificate: Path) -> dict:
    """Check a saved self-signed leaf by its exact pin, independent of IP SAN.

    The trust file validates the TLS handshake before headers are transmitted.
    Disabling hostname matching here permits a stable device certificate at a
    new private address; the explicit SHA-256 pin is still mandatory.
    """
    address, port = _status_target(url, token, fingerprint)
    context = ssl.create_default_context(cafile=str(certificate))
    context.check_hostname = False
    connection = HTTPSConnection(str(address), port=port, context=context, timeout=5)
    try:
        connection.connect()
        secured = connection.sock
        peer = secured.getpeercert(binary_form=True) if secured else None
        if not isinstance(peer, bytes) or not hmac.compare_digest(
            hashlib.sha256(peer).hexdigest(), fingerprint
        ):
            raise ValueError("The laptop certificate does not match its saved identity.")
        # This request uses the same socket whose pin was just verified.
        connection.request("GET", "/v1/status", headers={"Authorization": "Bearer " + token})
        response = connection.getresponse()
        payload = response.read(8193)
        if response.status != HTTP_OK_STATUS or len(payload) > MAX_DISCOVERY_RESPONSE_BYTES:
            raise ValueError("The laptop could not verify this connection.")
        status = json.loads(payload)
    finally:
        connection.close()
    if (
        not isinstance(status, dict)
        or status.get("name") != "naadan.ai"
        or status.get("connected") is not True
    ):
        raise ValueError("The laptop returned an invalid connection status.")
    return status
