"""Trusted device moves and pinned status, using real loopback TLS."""

import hashlib
from pathlib import Path

import pytest

from local_foundry.config import Config
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.mobile_identity import PhoneIdentity
from local_foundry.phone_discovery import LanAddress, pinned_status, preferred_address
from local_foundry.storage import Store


def test_preferred_lan_retains_current_real_interface_and_ignores_virtual_only(monkeypatch):
    choices = [
        LanAddress("192.168.1.39", 24, "Wi-Fi", True, False),
        LanAddress("10.0.0.2", 24, "Ethernet", False, False),
        LanAddress("172.29.0.1", 20, "vEthernet", False, True),
    ]
    monkeypatch.setattr("local_foundry.phone_discovery.lan_addresses", lambda: choices)
    assert preferred_address() == "192.168.1.39"
    assert preferred_address("10.0.0.2") == "10.0.0.2"
    assert preferred_address("192.168.1.100") == "192.168.1.39"
    monkeypatch.setattr("local_foundry.phone_discovery.lan_addresses", lambda: choices[-1:])
    assert preferred_address() is None


def test_real_tls_status_accepts_existing_device_pin_after_host_change(tmp_path):
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    helper = PhoneIdentity(config.home / "mobile")
    _, pin, token = helper.load_or_create("192.168.1.39")
    store = Store(config.home / "foundry.sqlite3")
    bridge = MobileBridge(object(), store, config)
    # Reuse the same helper even on systems without Windows persistence.
    bridge.identity = helper
    try:
        info = bridge.start("127.0.0.1", 0)
        assert info.fingerprint == pin
        status = pinned_status(info.url, token, pin, config.home / "mobile/cert.pem")
        assert status["name"] == "naadan.ai" and status["connected"]
        assert bridge.last_seen is None  # Laptop checks do not impersonate phones.
        with pytest.raises(ValueError, match="does not match"):
            pinned_status(info.url, token, "0" * 64, config.home / "mobile/cert.pem")
    finally:
        bridge.close()
        store.close()


def test_certificate_pin_is_checked_before_any_http_credentials(tmp_path, monkeypatch):
    helper = PhoneIdentity(tmp_path)
    _, _, token = helper.load_or_create("127.0.0.1")
    calls = []

    class Peer:
        def getpeercert(self, binary_form):
            return b"different certificate"

    class Connection:
        def __init__(self, *args, **kwargs):
            self.sock = Peer()

        def connect(self):
            pass

        def request(self, *args, **kwargs):
            calls.append(kwargs)

        def close(self):
            pass

    monkeypatch.setattr("local_foundry.phone_discovery.HTTPSConnection", Connection)
    with pytest.raises(ValueError, match="does not match"):
        pinned_status("https://127.0.0.1:8765", token, "0" * 64, tmp_path / "cert.pem")
    assert calls == []
    assert hashlib.sha256(b"different certificate").hexdigest() != "0" * 64


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.1.39:8765",
        "https://8.8.8.8:8765",
        "https://user@192.168.1.39:8765",
        "https://192.168.1.39:8765/?token=secret",
        "https://192.168.1.39:8765/another-path",
        "https://0.0.0.0:8765",
    ],
)
def test_invalid_status_target_is_rejected_without_a_network_request(url, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("A rejected target opened a socket")

    monkeypatch.setattr("local_foundry.phone_discovery.HTTPSConnection", forbidden)
    with pytest.raises(ValueError):
        pinned_status(url, "a" * 43, "0" * 64, Path("unused.pem"))
