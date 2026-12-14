"""Real loopback TLS checks; all credentials and data are temporary fixtures."""

import base64
import json
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from local_foundry.mobile_bridge import _Handler, _Server
from local_foundry.phone_limits import MAX_CONNECTIONS, MAX_UNAUTHENTICATED
from tests.test_mobile_bridge import bridge as bridge  # noqa: PLC0414 -- pytest fixture registration
from tests.test_mobile_bridge import request, terminal


def wait_for(condition):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("Expected local bridge event was not observed")


def secure_socket(service, info):
    context = ssl.create_default_context(cafile=str(service.config.home / "mobile/cert.pem"))
    raw = socket.create_connection(("127.0.0.1", int(info.url.rsplit(":", 1)[1])), timeout=3)
    return context.wrap_socket(raw, server_hostname="127.0.0.1")


def response_bytes(secure):
    output = b""
    while data := secure.recv(4096):
        output += data
        assert len(output) < 16000
    return output


def wire_headers(info, payload, *, method="GET", path="/v1/status", extra=""):
    host = info.url.removeprefix("https://")
    return (
        f"{method} {path} HTTP/1.1\r\nHost: {host}\r\nAuthorization: Bearer {payload['token']}\r\n{extra}\r\n"
    ).encode()


def test_unauthenticated_oversized_post_is_rejected_without_waiting_for_any_body(bridge):
    service, _, _, _, info, _, _, _ = bridge
    host = info.url.removeprefix("https://")
    with secure_socket(service, info) as secure:
        secure.sendall(
            (
                f"POST /v1/chat HTTP/1.1\r\nHost: {host}\r\n"
                "Authorization: Bearer invalid\r\nContent-Type: application/json\r\n"
                "Content-Length: 999999\r\n\r\n"
            ).encode()
        )
        secure.settimeout(2)
        result = response_bytes(secure)
    assert b"401" in result.split(b"\r\n", 1)[0]


def test_real_brute_force_lockout_expires_and_valid_authentication_recovers(bridge):
    service, _, _, client, _, _, _, _ = bridge
    now = [100.0]
    service.source_limits.clock = lambda: now[0]
    for _ in range(5):
        assert client.get("/v1/status", headers={"Authorization": "Bearer invalid"}).status_code == 401
    for _ in range(20):
        result = client.get("/v1/status", headers={"Authorization": "Bearer invalid"})
        assert result.status_code == 429 and result.headers["Retry-After"] == "1"
    assert client.get("/v1/status").status_code == 429
    now[0] += 1
    assert client.get("/v1/status").status_code == 200
    assert client.get("/v1/status", headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_pending_tls_connections_have_a_hard_cap_and_release_capacity(bridge):
    service, _, _, client, info, _, _, _ = bridge
    address = ("127.0.0.1", int(info.url.rsplit(":", 1)[1]))
    sockets = []
    try:
        sockets = [socket.create_connection(address, timeout=2) for _ in range(MAX_UNAUTHENTICATED)]
        wait_for(lambda: len(service._server._pending) == MAX_UNAUTHENTICATED)
        with socket.create_connection(address, timeout=2) as excess:
            assert excess.recv(1) == b""
        assert len(service._server._pending) == MAX_UNAUTHENTICATED
        assert MAX_CONNECTIONS == 8
    finally:
        for connection in sockets:
            connection.close()
    wait_for(lambda: not service._server._pending)
    assert client.get("/v1/status").status_code == 200


def test_listener_replacement_shares_capacity_including_pending_tls(bridge):
    service, _, _, _, _, _, _, _ = bridge
    context, _, _ = service.identity.load_or_create("127.0.0.1")
    replacement = _Server(("127.0.0.1", 0), service, context)
    try:
        assert replacement.capacity is service._server.capacity
        assert replacement.unauthenticated is service._server.unauthenticated
        assert replacement._authentication_lock is service._server._authentication_lock
        assert all(replacement.unauthenticated.acquire(False) for _ in range(MAX_UNAUTHENTICATED))
        assert not service._server.unauthenticated.acquire(False)
        for _ in range(MAX_UNAUTHENTICATED):
            replacement.unauthenticated.release()
    finally:
        replacement.server_close()


def test_keep_alive_and_pipeline_do_not_expand_request_or_worker_budget(bridge):
    service, _, _, _, info, payload, _, _ = bridge
    with secure_socket(service, info) as secure:
        packet = wire_headers(info, payload, extra="Connection: keep-alive\r\n")
        secure.sendall(packet + packet)
        result = response_bytes(secure)
    assert result.count(b"HTTP/1.0 200") == 1
    assert b"Connection: close" in result


def test_duplicate_authentication_and_host_headers_are_rejected(bridge):
    service, _, _, _, info, payload, _, _ = bridge
    for extra, status in [
        ("Authorization: Bearer other\r\n", b"401"),
        ("Host: attacker.invalid\r\n", b"400"),
    ]:
        with secure_socket(service, info) as secure:
            secure.sendall(wire_headers(info, payload, extra=extra))
            assert status in response_bytes(secure).split(b"\r\n", 1)[0]


def test_malformed_request_errors_do_not_reflect_or_log_a_hostile_request_line(bridge):
    service, _, _, _, info, _, _, _ = bridge
    marker = b"private-token-and-chat-body"
    with secure_socket(service, info) as secure:
        secure.sendall(b"INVALID /" + marker + b" HTTP/1.1\r\nHost: localhost\r\n\r\n")
        result = response_bytes(secure)
    assert b"501" in result.split(b"\r\n", 1)[0]
    assert marker not in result
    assert marker.decode() not in (service.config.home / "logs/phone-bridge.jsonl").read_text()


def test_slow_zip_export_does_not_hold_the_bridge_state_lock(bridge, monkeypatch):
    service, _, _, client, _, _, _, _ = bridge
    started, release = Event(), Event()
    site_id, version_id = str(uuid4()), str(uuid4())
    monkeypatch.setattr(service.sites.library, "get_site", lambda _: {"current_version_id": version_id})

    def export(*_args):
        started.set()
        assert release.wait(4)
        return b"bounded fixture archive"

    monkeypatch.setattr(service.sites.library, "export_zip", export)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(client.get, f"/v1/sites/{site_id}/export")
        try:
            assert started.wait(2)
            poll = pool.submit(client.get, "/v1/status")
            assert poll.result(timeout=2).status_code == 200
        finally:
            release.set()
        assert future.result(timeout=3).status_code == 200


def test_rotation_revokes_old_token_preserves_certificate_and_active_work(bridge):
    service, api, store, client, info, payload, _, _ = bridge
    api.waiting = True
    job = client.post("/v1/chat", json=request()).json()
    assert api.started.wait(2)
    certificate = (service.config.home / "mobile/cert.pem").read_bytes()
    updated = service.rotate_credential()
    fresh = json.loads(base64.urlsafe_b64decode(updated.pairing_code.split(":", 1)[1] + "=="))
    assert fresh["token"] != payload["token"] and updated.fingerprint == info.fingerprint
    assert (service.config.home / "mobile/cert.pem").read_bytes() == certificate
    assert service.last_seen is None and service.is_busy()
    assert client.get("/v1/status").status_code == 401
    client.headers["Authorization"] = "Bearer " + fresh["token"]
    assert client.get("/v1/jobs/" + job["id"]).status_code == 200
    api.release.set()
    assert terminal(client, job)["state"] == "finished"
    assert store.messages(job["conversation_id"])[-1]["status"] == "finished"


def test_rotation_during_body_read_cannot_admit_work_with_a_revoked_credential(bridge, monkeypatch):
    service, api, store, _, info, payload, _, _ = bridge
    entered = Event()
    original = _Handler._body

    def body(handler):
        entered.set()
        return original(handler)

    monkeypatch.setattr(_Handler, "_body", body)
    raw = json.dumps(request()).encode()
    with secure_socket(service, info) as secure:
        secure.sendall(
            wire_headers(
                info,
                payload,
                method="POST",
                path="/v1/chat",
                extra=f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\n",
            )
        )
        assert entered.wait(2)
        service.rotate_credential()
        secure.sendall(raw)
        assert b"401" in response_bytes(secure).split(b"\r\n", 1)[0]
    assert not api.calls and store.rows("SELECT * FROM messages") == []


def test_explicit_renewal_requires_pause_changes_pin_and_rejects_old_credentials(bridge):
    service, _, _, old_client, info, payload, _, _ = bridge
    with pytest.raises(RuntimeError, match="Pause phone access"):
        service.renew_certificate("127.0.0.1", 0)
    service.stop()
    updated = service.renew_certificate("127.0.0.1", 0)
    assert updated.fingerprint != info.fingerprint
    fresh = json.loads(base64.urlsafe_b64decode(updated.pairing_code.split(":", 1)[1] + "=="))
    with pytest.raises(httpx.ConnectError):
        old_client.get(updated.url + "/v1/status")
    with httpx.Client(
        base_url=updated.url,
        trust_env=False,
        verify=ssl.create_default_context(cafile=str(service.config.home / "mobile/cert.pem")),
    ) as new:
        assert (
            new.get("/v1/status", headers={"Authorization": "Bearer " + payload["token"]}).status_code == 401
        )
        assert new.get("/v1/status", headers={"Authorization": "Bearer " + fresh["token"]}).status_code == 200


def test_failed_socket_write_is_not_a_completed_request_and_transport_logs_are_private(bridge):
    service, _, _, _, _, _, _, _ = bridge
    handler = object.__new__(_Handler)
    handler.server = SimpleNamespace(bridge=service)
    handler.command = "GET"
    handler.send_response = lambda _: None
    handler.send_header = lambda *_: None
    handler.end_headers = lambda: None

    def fail(_):
        raise OSError("secret token header chat body must not leak")

    handler.wfile = SimpleNamespace(write=fail)
    handler._json(200, {"safe": True})
    service._server.handle_error(None, ("192.168.99.99", 1234))
    rows = [
        json.loads(row) for row in (service.config.home / "logs/phone-bridge.jsonl").read_text().splitlines()
    ]
    assert rows[-2:] == [
        {"event": "response_disconnected", "status": 200, "count": 1},
        {"event": "transport_error", "status": 500, "count": 1},
    ]
    assert "secret" not in str(rows) and "192.168.99.99" not in str(rows)
