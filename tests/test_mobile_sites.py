"""Rerunnable Sites contract checks over authenticated real loopback TLS.

Generation is controlled; files, history, receipts, TLS and HTTP are real.
"""

import base64
import hashlib
import io
import json
import ssl
import sys
import time
import zipfile
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from jsonschema import Draft202012Validator

from local_foundry.mobile_bridge import MobileBridge, _APIError
from tests import test_mobile_bridge as mobile_fixture
from tests.test_site_jobs import ControlledBuild, request

bridge = mobile_fixture.bridge


def terminal(client, job):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        response = client.get("/v1/site-jobs/" + job["id"])
        assert response.status_code == 200
        current = response.json()["job"]
        if current["state"] in {"finished", "failed", "stopped"}:
            return current
        time.sleep(0.01)
    raise AssertionError("Controlled Sites HTTP job did not finish")


def test_sites_http_create_replay_versions_restore_bundle_and_export(bridge, monkeypatch):
    service, api, store, client, *_ = bridge
    build = ControlledBuild().install(monkeypatch)
    body = request()
    first = client.post("/v1/sites", json=body)
    assert first.status_code == 202
    first = terminal(client, first.json()["job"])
    assert first["state"] == "finished"
    spec = json.loads(Path("postman/specs/sites.openapi.json").read_text(encoding="utf-8"))
    Draft202012Validator(spec["components"]["schemas"]["Job"]).validate(first)
    root = "/v1/sites/" + first["site_id"]
    assert client.post("/v1/sites", json=body).json()["job"]["id"] == first["id"]
    assert len(build.calls) == 1
    assert client.get("/v1/sites").json()["sites"][0]["id"] == first["site_id"]
    version = first["version_id"]
    revised = client.post(
        root + "/revisions", json={"prompt": "Change the heading", "request_id": str(uuid4())}
    )
    assert revised.status_code == 202
    revised = terminal(client, revised.json()["job"])
    assert revised["state"] == "finished" and revised["version_id"] != version
    site = client.get(root).json()["site"]
    assert len(site["versions"]) == 2
    restored = client.post(root + "/restore", json={"version_id": version})
    assert restored.status_code == 200 and restored.json()["site"]["current_version_id"] == version
    for suffix in ("/bundle", "/versions/" + version + "/bundle"):
        bundle = client.get(root + suffix).json()
        assert bundle["version_id"] == version
        assert set(bundle["files"]) == {"index.html", "style.css", "app.js"}
    for suffix in ("/export", "/versions/" + version + "/export"):
        export = client.get(root + suffix).json()
        raw = base64.b64decode(export["data_base64"], validate=True)
        assert len(raw) == export["bytes"] <= 350000
        assert hashlib.sha256(raw).hexdigest() == export["sha256"]
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            assert set(archive.namelist()) == {"index.html", "style.css", "app.js"}
    assert store.rows("SELECT * FROM conversations") == []
    assert store.rows("SELECT * FROM messages") == []


def test_sites_routes_inherit_auth_host_origin_and_fixed_path_rules(bridge):
    service, api, store, client, *_ = bridge
    identifier = str(uuid4())
    for path in [
        "/v1/sites",
        "/v1/sites/" + identifier,
        "/v1/site-jobs/" + identifier,
        "/v1/sites/" + identifier + "/bundle",
        "/v1/sites/" + identifier + "/export",
    ]:
        assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get(path, headers={"Origin": "https://attacker.invalid"}).status_code == 403
        assert client.get(path, headers={"Host": "attacker.invalid"}).status_code == 400
        assert client.get(path + "?version=latest").status_code == 400
    assert client.delete("/v1/sites/" + identifier).status_code == 404
    assert client.get("/v1/sites/../../foundry.sqlite3").status_code == 404
    assert service.sites.library.list_sites() == []


@pytest.mark.parametrize(
    "override",
    [
        {"prompt": ""},
        {"prompt": "x" * 8001},
        {"prompt": "\x00bad"},
        {"prompt": "\ud800"},
        {"title": "\ud800"},
        {"title": "\x00"},
        {"title": "x" * 81},
        {"request_id": "BAD"},
        {"untrusted_path": "../../"},
    ],
)
def test_sites_invalid_inputs_never_reserve_or_create(bridge, override):
    service, api, store, client, *_ = bridge
    body = {**request(), **override}
    response = client.post(
        "/v1/sites", content=json.dumps(body).encode("ascii"), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert service.sites.library.list_sites() == []
    assert store.rows("SELECT * FROM settings WHERE key LIKE 'sites_request:%'") == []


def test_sites_busy_cancel_and_failed_revision_keep_checked_version(bridge, monkeypatch):
    service, api, store, client, *_ = bridge
    ControlledBuild().install(monkeypatch)
    first = terminal(client, client.post("/v1/sites", json=request()).json()["job"])
    root = "/v1/sites/" + first["site_id"]
    build = ControlledBuild(waiting=True).install(monkeypatch)
    response = client.post(root + "/revisions", json={"prompt": "A change", "request_id": str(uuid4())})
    active = response.json()["job"]
    assert build.started.wait(1)
    assert client.get("/v1/status").json()["busy"] is True
    assert client.post("/v1/sites", json=request()).status_code == 409
    assert client.post("/v1/chat", json={"prompt": "Hi", "request_id": str(uuid4())}).status_code == 409
    assert client.post(root + "/restore", json={"version_id": first["version_id"]}).status_code == 409
    assert client.post("/v1/site-jobs/" + active["id"] + "/cancel", json={"extra": True}).status_code == 400
    assert client.post("/v1/site-jobs/" + active["id"] + "/cancel", json={}).status_code == 200
    assert terminal(client, active)["state"] == "stopped"
    assert client.get(root).json()["site"]["current_version_id"] == first["version_id"]
    ControlledBuild(passed=False).install(monkeypatch)
    failed = terminal(
        client,
        client.post(
            root + "/revisions", json={"prompt": "A failed change", "request_id": str(uuid4())}
        ).json()["job"],
    )
    assert failed["state"] == "failed"
    assert client.get(root).json()["site"]["current_version_id"] == first["version_id"]
    assert client.get(root + "/export").status_code == 200


@pytest.mark.skipif(sys.platform != "win32", reason="Persistent pairing requires Windows DPAPI.")
def test_sites_receipt_and_pairing_survive_bridge_restart(bridge, monkeypatch):
    service, api, store, client, info, payload, *_ = bridge
    build = ControlledBuild().install(monkeypatch)
    body = request()
    accepted = terminal(client, client.post("/v1/sites", json=body).json()["job"])
    service.close()
    restarted = MobileBridge(api, store, service.config)
    try:
        next_info = restarted.start("127.0.0.1", 0)
        assert next_info.fingerprint == info.fingerprint
        with httpx.Client(
            base_url=next_info.url,
            trust_env=False,
            verify=ssl.create_default_context(cafile=str(service.config.home / "mobile/cert.pem")),
            headers={"Authorization": "Bearer " + payload["token"]},
        ) as connection:
            replay = connection.post("/v1/sites", json=body)
            assert replay.status_code == 202 and replay.json()["job"]["id"] == accepted["id"]
            assert connection.get("/v1/sites/" + accepted["site_id"] + "/bundle").status_code == 200
        assert len(build.calls) == 1
    finally:
        restarted.close()


def test_sites_unchecked_missing_versions_and_tampered_source_are_not_exported(bridge, monkeypatch):
    service, api, store, client, *_ = bridge
    draft = service.sites.library.create_site("Unbuilt", "A request")
    root = "/v1/sites/" + draft["id"]
    assert client.get(root + "/bundle").status_code == 404
    assert client.get(root + "/export").status_code == 404
    assert client.post(root + "/restore", json={"version_id": str(uuid4())}).status_code == 404
    ControlledBuild().install(monkeypatch)
    built = terminal(client, client.post("/v1/sites", json=request()).json()["job"])
    root = "/v1/sites/" + built["site_id"]
    folder = service.sites.library.version_folder(built["site_id"])
    (folder / "private.txt").write_text("never publicly served", encoding="utf-8")
    assert client.get(root + "/bundle").status_code == 200
    (folder / "app.js").write_text("tampered source", encoding="utf-8")
    for suffix in ("/bundle", "/export"):
        assert client.get(root + suffix).status_code == 400


def test_closing_revokes_phone_admission_before_sites_are_joined(bridge, monkeypatch):
    service, *_ = bridge
    original_close = service.sites.close
    observed = []

    def close_sites():
        with pytest.raises(_APIError) as error:
            service._route("POST", "/v1/sites", request())
        observed.append(error.value.status)
        original_close()

    monkeypatch.setattr(service.sites, "close", close_sites)
    service.close()
    assert observed == [503]


def test_sites_detail_does_not_reveal_private_backend_exception(bridge):
    service, api, store, client, *_ = bridge
    library = service.sites.library
    site = library.create_site("Private error boundary", "Keep the request")
    with library.build_guard(site["id"]):
        attempt, folder = library.begin_attempt(site["id"], "Keep the request")
        library.update_attempt(
            site["id"], attempt, state="failed", error="private-backend-credential-must-not-leak"
        )
    response = client.get("/v1/sites/" + site["id"])
    assert response.status_code == 200
    assert "private-backend-credential" not in response.text
    assert "private-backend-credential" in (folder / "attempt.json").read_text(encoding="utf-8")
