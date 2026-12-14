"""Saved phone address validation; the bridge retains authentication and TLS."""

import ipaddress

MIN_PHONE_PORT = 1024
MAX_PHONE_PORT = 65535


def saved_connection(value: object) -> tuple[str, int] | None:
    if not isinstance(value, dict):
        return None
    host, port = value.get("host"), value.get("port")
    if not isinstance(host, str) or type(port) is not int or not MIN_PHONE_PORT <= port <= MAX_PHONE_PORT:
        return None
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        return None
    if not address.is_private or address.is_reserved or address.is_unspecified or address.is_multicast:
        return None
    return host, port
