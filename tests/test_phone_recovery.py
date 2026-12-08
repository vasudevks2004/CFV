"""Abrupt-process recovery and retry checks using actual TLS and SQLite."""

import base64
import json
import ssl
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from local_foundry.config import Config
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.storage import Store

CHILD = r"""
from pathlib import Path
import json, sys, time
from local_foundry.config import Config
from local_foundry.mobile_bridge import MobileBridge
from local_foundry.storage import Store
class BlockingModel:
    def stream(self, *args):
        yield {'message': {'content': 'Saved before the crash.'}}
        while True:
            time.sleep(.05)
root = Path(sys.argv[1])
config = Config(home=root/'data', project_root=root/'projects')
config.prepare()
store = Store(config.home/'foundry.sqlite3')
bridge = MobileBridge(BlockingModel(), store, config)
info = bridge.start('127.0.0.1', 0)
(root/'ready.json').write_text(json.dumps({'url': info.url, 'code': info.pairing_code}))
while True:
    time.sleep(.05)
"""


class RecordingModel:
    def __init__(self):
        self.calls = []

    def stream(self, model, messages, *args):
        self.calls.append(messages)
        yield {"message": {"content": "A fresh completed response."}}


def wait_for(operation, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = operation()
        if result:
            return result
        time.sleep(0.02)
    raise AssertionError("Recovery fixture did not reach the expected state")


@pytest.mark.skipif(sys.platform != "win32", reason="Persistent pairing requires Windows DPAPI.")
def test_killed_phone_server_retains_partial_output_and_never_replays_the_same_request(tmp_path):
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", CHILD, str(tmp_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        cwd=Path(__file__).resolve().parents[1],
    )
    try:
        wait_for(lambda: (tmp_path / "ready.json").exists() or process.poll() is not None)
        assert process.poll() is None, (
            process.stderr.read().decode(errors="replace") if process.poll() is not None else ""
        )
        ready = json.loads((tmp_path / "ready.json").read_text())
        payload = json.loads(base64.urlsafe_b64decode(ready["code"].split(":", 1)[1] + "=="))
        verify = ssl.create_default_context(cafile=str(tmp_path / "data/mobile/cert.pem"))
        headers = {"Authorization": "Bearer " + payload["token"]}
        body = {"prompt": "Keep my unfinished answer", "request_id": str(uuid4())}
        with httpx.Client(
            base_url=ready["url"], verify=verify, headers=headers, trust_env=False, timeout=8
        ) as client:
            accepted = client.post("/v1/chat", json=body)
            assert accepted.status_code == 202
            job = accepted.json()
            wait_for(lambda: client.get("/v1/jobs/" + job["id"]).json()["text"] == "Saved before the crash.")
        # No graceful bridge.close() or Store.close(): this exercises real WAL
        # recovery and excludes a finalizer saving the response on our behalf.
        process.kill()
        process.wait(timeout=5)
        config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
        store = Store(config.home / "foundry.sqlite3")
        model = RecordingModel()
        restarted = MobileBridge(model, store, config)
        try:
            info = restarted.start("127.0.0.1", 0)
            with httpx.Client(
                base_url=info.url,
                verify=ssl.create_default_context(cafile=str(config.home / "mobile/cert.pem")),
                headers=headers,
                trust_env=False,
                timeout=8,
            ) as client:
                recovered = client.get("/v1/jobs/" + job["id"])
                assert recovered.status_code == 200
                assert recovered.json()["state"] == "stopped"
                assert recovered.json()["text"] == "Saved before the crash."
                assert "Interrupted" in recovered.json()["error"]
                repeated = client.post("/v1/chat", json=body)
                assert repeated.status_code == 200
                assert repeated.json()["id"] == job["id"]
                assert model.calls == []
                assert len(store.messages(job["conversation_id"])) == 2
                changed = {**body, "prompt": "Different content"}
                assert client.post("/v1/chat", json=changed).status_code == 409
                # A deliberate new request is allowed, and interrupted model
                # text is excluded from the next model context.
                fresh = client.post(
                    "/v1/chat",
                    json={
                        "prompt": "Continue safely",
                        "request_id": str(uuid4()),
                        "conversation_id": job["conversation_id"],
                    },
                ).json()
                wait_for(lambda: client.get("/v1/jobs/" + fresh["id"]).json()["state"] == "finished")
                assert "Saved before the crash." not in json.dumps(model.calls)
        finally:
            restarted.close()
            store.close()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if process.stderr:
            process.stderr.close()


def test_cache_eviction_keeps_durable_request_deduplication_and_old_job_polling(tmp_path):
    import local_foundry.mobile_bridge as module

    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "foundry.sqlite3")
    model = RecordingModel()
    bridge = MobileBridge(model, store, config)
    info = bridge.start("127.0.0.1", 0)
    payload = json.loads(base64.urlsafe_b64decode(info.pairing_code.split(":", 1)[1] + "=="))
    old_limit = module.MAX_JOBS
    module.MAX_JOBS = 2
    try:
        with httpx.Client(
            base_url=info.url,
            verify=ssl.create_default_context(cafile=str(config.home / "mobile/cert.pem")),
            headers={"Authorization": "Bearer " + payload["token"]},
            trust_env=False,
            timeout=8,
        ) as client:
            original = {"prompt": "First request", "request_id": str(uuid4())}
            first = None
            for number in range(4):
                body = (
                    original
                    if number == 0
                    else {"prompt": f"Later request {number}", "request_id": str(uuid4())}
                )
                job = client.post("/v1/chat", json=body).json()
                # The fixture callback completes before this loop advances.
                wait_for(lambda: client.get("/v1/jobs/" + job["id"]).json()["state"] == "finished")  # noqa: B023
                if number == 0:
                    first = job
            assert first["id"] not in bridge._jobs
            assert client.get("/v1/jobs/" + first["id"]).json()["state"] == "finished"
            replay = client.post("/v1/chat", json=original)
            assert replay.status_code == 200
            assert replay.json()["id"] == first["id"]
            assert len(model.calls) == 4
            assert len(bridge._jobs) <= 2
            assert client.delete("/v1/conversations/" + str(first["conversation_id"])).status_code == 200
            assert client.get("/v1/jobs/" + first["id"]).status_code == 404
            assert store.phone_job(request_id=original["request_id"]) is None
    finally:
        module.MAX_JOBS = old_limit
        bridge.close()
        store.close()
