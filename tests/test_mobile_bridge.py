"""Real loopback TLS requests; model output is a local deterministic fixture."""

import base64
import hashlib
import json
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import httpx
import pytest

from local_foundry.config import Config
from local_foundry.mobile_bridge import MAX_BODY_BYTES, MAX_REPLY_CHARS, MobileBridge
from local_foundry.storage import Store


class FixtureAPI:
    def __init__(self):
        self.calls = []
        self.started = Event()
        self.release = Event()
        self.waiting = False
        self.fail = False
        self.oversize = False

    def stream(self, model, messages, cancel, context):
        self.calls.append((model, messages, context))
        self.started.set()
        yield {"message": {"content": "A partial "}}
        if self.waiting:
            while not self.release.wait(0.01):
                cancel.check()
        cancel.check()
        if self.fail:
            raise RuntimeError("private-backend-credential-must-not-leak")
        yield {"message": {"content": "x" * (MAX_REPLY_CHARS + 1) if self.oversize else "local response."}}


@pytest.fixture
def bridge(tmp_path):
    config = Config(home=tmp_path / "data", project_root=tmp_path / "projects")
    config.prepare()
    store = Store(config.home / "foundry.sqlite3")
    api = FixtureAPI()
    changed = []
    indicator = []
    service = MobileBridge(
        api, store, config, changed=lambda: changed.append(True), indicator=indicator.append
    )
    info = service.start("127.0.0.1", 0)
    payload = json.loads(base64.urlsafe_b64decode(info.pairing_code.split(":", 1)[1] + "=="))
    client = httpx.Client(
        base_url=info.url,
        verify=ssl.create_default_context(cafile=str(config.home / "mobile/cert.pem")),
        trust_env=False,
        timeout=8,
        headers={"Authorization": "Bearer " + payload["token"]},
    )
    yield service, api, store, client, info, payload, changed, indicator
    api.release.set()
    service.close()
    client.close()
    store.close()


def request(prompt="Hello from my phone", **extra):
    return {"prompt": prompt, "request_id": str(uuid4()), **extra}


def terminal(client, job):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        response = client.get("/v1/jobs/" + job["id"])
        assert response.status_code == 200
        data = response.json()
        if data["state"] in {"finished", "failed", "stopped"}:
            return data
        time.sleep(0.01)
    raise AssertionError("Phone model fixture did not finish")


def test_pairing_tls_pin_and_encrypted_key(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    assert payload["version"] == 1
    assert payload["url"] == info.url
    assert len(payload["token"]) == 43
    assert len(payload["fingerprint"]) == 64
    assert info.pairing_code not in repr(info)
    context = ssl.create_default_context(cafile=str(service.config.home / "mobile/cert.pem"))
    with (
        socket.create_connection(("127.0.0.1", int(info.url.rsplit(":", 1)[1]))) as raw,
        context.wrap_socket(raw, server_hostname="127.0.0.1") as secure,
    ):
        assert hashlib.sha256(secure.getpeercert(binary_form=True)).hexdigest() == payload["fingerprint"]
    key = (service.config.home / "mobile/key.pem").read_text()
    assert "ENCRYPTED PRIVATE KEY" in key
    assert payload["token"] not in key
    result = client.get("/v1/status")
    assert result.status_code == 200
    assert result.json() == {
        "name": "naadan.ai",
        "model": service.config.model,
        "connected": True,
        "busy": False,
    }
    assert result.headers["cache-control"] == "no-store"


def test_authentication_origin_host_and_fixed_routes(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    for path in ["/v1/status", "/v1/conversations", "/v1/jobs/" + str(uuid4())]:
        assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/v1/status", headers={"Origin": "https://attacker.invalid"}).status_code == 403
    assert client.get("/v1/status", headers={"Host": "attacker.invalid"}).status_code == 400
    assert client.get("/v1/status?token=" + payload["token"]).status_code == 400
    for path in ["/api/chat", "/v1/tools", "/v1/plugins", "/../foundry.sqlite3"]:
        assert client.get(path).status_code == 404
    response = client.options("/v1/status")
    assert response.status_code == 405
    assert "access-control-allow-origin" not in response.headers
    assert api.calls == []


def test_only_authenticated_native_phone_requests_update_connection_status(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    assert service.last_seen is None
    assert client.get("/v1/status").status_code == 200
    assert service.last_seen is None
    headers = {"User-Agent": "naadan.ai Android/1.1"}
    assert client.get("/v1/status", headers={**headers, "Authorization": "Bearer wrong"}).status_code == 401
    assert service.last_seen is None
    assert client.get("/v1/status", headers=headers).status_code == 200
    first_seen = service.last_seen
    assert first_seen is not None
    assert changed == [True]
    assert client.get("/v1/status", headers=headers).status_code == 200
    assert service.last_seen >= first_seen
    assert changed == [True]


@pytest.mark.skipif(sys.platform != "win32", reason="Persistent pairing requires Windows DPAPI.")
def test_pairing_survives_a_new_desktop_bridge_instance(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    service.close()
    restarted = MobileBridge(api, store, service.config)
    try:
        new_info = restarted.start("127.0.0.1", 0)
        assert new_info.fingerprint == info.fingerprint
        with httpx.Client(
            base_url=new_info.url,
            verify=ssl.create_default_context(cafile=str(service.config.home / "mobile/cert.pem")),
            trust_env=False,
        ) as new_client:
            response = new_client.get("/v1/status", headers={"Authorization": "Bearer " + payload["token"]})
        assert response.status_code == 200
    finally:
        restarted.close()


def test_phone_chat_poll_and_shared_history(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    result = client.post("/v1/chat", json=request())
    assert result.status_code == 202
    job = terminal(client, result.json())
    assert job["state"] == "finished"
    assert job["text"] == "A partial local response."
    assert api.calls[0][0] == service.config.model
    assert api.calls[0][2] == service.config.context
    assert api.calls[0][1][-1] == {"role": "user", "content": "Hello from my phone"}
    conversations = client.get("/v1/conversations").json()["conversations"]
    assert conversations == [{"id": job["conversation_id"], "title": "Hello from my phone"}]
    detail = client.get("/v1/conversations/" + str(job["conversation_id"])).json()
    assert [message["role"] for message in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][-1]["status"] == "finished"
    assert changed == [True, True]
    assert indicator[-1] == "OFFLINE · local processing"


def test_idempotent_concurrent_send_and_payload_conflict(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    body = request()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post("/v1/chat", json=body), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 202]
    assert responses[0].json()["id"] == responses[1].json()["id"]
    terminal(client, responses[0].json())
    assert len(api.calls) == 1
    assert len(store.rows("SELECT * FROM messages WHERE role='user'")) == 1
    body["prompt"] = "A different message"
    assert client.post("/v1/chat", json=body).status_code == 409


def test_busy_stop_and_partial_history(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    api.waiting = True
    response = client.post("/v1/chat", json=request())
    job = response.json()
    assert api.started.wait(1)
    assert client.get("/v1/status").json()["busy"]
    assert client.post("/v1/chat", json=request("Another request")).status_code == 409
    with pytest.raises(RuntimeError, match="phone response"):
        service.replace_api(FixtureAPI())
    with pytest.raises(RuntimeError, match="phone response"), service.desktop_guard():
        pytest.fail("Must not reconfigure or start desktop work during phone inference")
    assert client.post("/v1/jobs/" + job["id"] + "/stop", json={}).status_code == 200
    stopped = terminal(client, job)
    assert stopped["state"] == "stopped"
    assert stopped["text"] == "A partial "
    assert store.messages(job["conversation_id"])[-1]["status"] == "stopped"


def test_desktop_busy_prevents_admitting_phone_work(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    service.desktop_busy = lambda: True
    assert client.get("/v1/status").json()["busy"]
    assert client.post("/v1/chat", json=request()).status_code == 409
    assert api.calls == []
    assert store.rows("SELECT * FROM messages") == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"prompt": "", "request_id": str(uuid4())},
        {"prompt": "x" * 12001, "request_id": str(uuid4())},
        {"prompt": "Hi", "request_id": "not-a-uuid"},
        {"prompt": "Hi", "request_id": str(uuid4()), "model": "remote"},
        {"prompt": "Hi", "request_id": str(uuid4()), "conversation_id": True},
        {"prompt": "Hi", "request_id": str(uuid4()), "conversation_id": -1},
    ],
)
def test_invalid_chat_requests_do_not_write_or_run(bridge, body):
    service, api, store, client, info, payload, changed, indicator = bridge
    assert client.post("/v1/chat", json=body).status_code == 400
    assert api.calls == []
    assert store.rows("SELECT * FROM messages") == []


def test_body_limit_json_content_type_and_unknown_conversation(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    assert client.post("/v1/chat", json=request("x" * MAX_BODY_BYTES)).status_code == 413
    assert (
        client.post("/v1/chat", content=b"{invalid", headers={"Content-Type": "application/json"}).status_code
        == 400
    )
    assert client.post("/v1/chat", json=[]).status_code == 400
    assert client.post("/v1/chat", content=b"hello").status_code == 415
    assert client.post("/v1/chat", json=request(conversation_id=999)).status_code == 404
    assert client.get("/v1/conversations/999").status_code == 404
    assert api.calls == []


@pytest.mark.parametrize("failure", ["fail", "oversize"])
def test_backend_failures_are_safe_and_persist_as_failed(bridge, failure):
    service, api, store, client, info, payload, changed, indicator = bridge
    setattr(api, failure, True)
    response = client.post("/v1/chat", json=request())
    job = terminal(client, response.json())
    assert job["state"] == "failed"
    assert "private-backend-credential" not in json.dumps(job)
    assert job["text"] == "A partial "
    assert store.messages(job["conversation_id"])[-1]["status"] == "failed"


def test_shutdown_cancels_worker_and_remembers_pairing_until_explicit_reset(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    api.waiting = True
    response = client.post("/v1/chat", json=request())
    assert api.started.wait(1)
    service.stop()
    assert not service.running
    assert not service.is_busy()
    assert service.info is None
    assert store.messages(response.json()["conversation_id"])[-1]["status"] == "stopped"
    new_info = service.start("127.0.0.1", 0)
    assert new_info.pairing_code != info.pairing_code
    assert new_info.fingerprint == info.fingerprint
    with httpx.Client(
        base_url=new_info.url,
        verify=ssl.create_default_context(cafile=str(service.config.home / "mobile/cert.pem")),
        trust_env=False,
    ) as new_client:
        assert (
            new_client.get("/v1/status", headers={"Authorization": "Bearer " + payload["token"]}).status_code
            == 200
        )
    with pytest.raises(httpx.ConnectError):
        client.get("/v1/status")
    service.stop()
    service.reset_pairing()
    reset_info = service.start("127.0.0.1", 0)
    assert reset_info.fingerprint != info.fingerprint


def test_history_is_bounded_and_excludes_unfinished_response_from_next_prompt(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    conversation = store.conversation("Existing desktop chat")
    for _i in range(60):
        store.message(conversation, "user", "x" * 40000)
    store.message(conversation, "assistant", "unfinished-secret-example", "stopped")
    detail = client.get("/v1/conversations/" + str(conversation)).json()
    assert detail["truncated"]
    assert sum(len(item["content"]) for item in detail["messages"]) <= 120000
    response = client.post(
        "/v1/chat", json=request("Continue the conversation", conversation_id=conversation)
    )
    terminal(client, response.json())
    assert api.calls[0][1][-1]["content"] == "Continue the conversation"
    assert "unfinished-secret-example" not in json.dumps(api.calls[0][1])


def test_delete_chat_removes_messages_search_and_cached_jobs(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    job = terminal(client, client.post("/v1/chat", json=request("uniquedeletiontopic")).json())
    conversation = job["conversation_id"]
    assert store.rows("SELECT rowid FROM message_search WHERE message_search MATCH 'uniquedeletiontopic'")
    assert client.delete("/v1/conversations/" + str(conversation)).json()["deleted"]
    assert store.messages(conversation) == []
    assert (
        store.rows("SELECT rowid FROM message_search WHERE message_search MATCH 'uniquedeletiontopic'") == []
    )
    assert client.get("/v1/jobs/" + job["id"]).status_code == 404
    assert client.get("/v1/conversations/" + str(conversation)).status_code == 404
    assert client.delete("/v1/conversations/" + str(conversation)).status_code == 404


def test_delete_chat_is_blocked_while_a_response_is_running(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    api.waiting = True
    job = client.post("/v1/chat", json=request()).json()
    assert api.started.wait(1)
    assert client.delete("/v1/conversations/" + str(job["conversation_id"])).status_code == 409
    assert store.messages(job["conversation_id"])


def test_work_mode_uses_real_plan_and_draft_pipeline(bridge):
    from tests.test_work_tasks import DraftAPI

    service, api, store, client, info, payload, changed, indicator = bridge
    draft_api = DraftAPI()
    service.replace_api(draft_api)
    response = client.post("/v1/chat", json=request("Write a proposal", mode="work"))
    assert response.status_code == 202
    job = terminal(client, response.json())
    assert job["mode"] == "work"
    assert job["state"] == "finished"
    assert all(step["state"] == "finished" for step in job["steps"])
    assert "A useful draft." in job["text"]
    assert list(service.config.project_root.rglob("result.md"))
    assert client.post("/v1/chat", json=request(mode="unsupported")).status_code == 400


def test_phone_visual_response_is_saved_and_reloaded_without_another_model_call(bridge):
    from local_foundry.lesson_visuals import has_visual

    service, api, store, client, info, payload, changed, indicator = bridge
    job = terminal(
        client, client.post("/v1/chat", json=request("Explain Django render() vs redirect().")).json()
    )
    assert job["state"] == "finished"
    assert has_visual(job["text"])
    assert len(api.calls) == 1
    saved = client.get("/v1/conversations/" + str(job["conversation_id"])).json()["messages"]
    assert saved[-1]["content"] == job["text"]
    assert client.get("/v1/jobs/" + job["id"]).json()["text"] == job["text"]


def test_preference_question_is_durable_idempotent_and_choice_resumes_topic(bridge):
    from local_foundry.answer_preferences import QUESTION_TEXT

    service, api, store, client, info, payload, changed, indicator = bridge
    body = request("Teach me Django.")
    first = terminal(client, client.post("/v1/chat", json=body).json())
    assert first["text"] == QUESTION_TEXT and first["answer_preferences"]["pending_question"]
    assert api.calls == []
    retried = client.post("/v1/chat", json=body).json()
    assert retried["id"] == first["id"] and api.calls == []
    cid = first["conversation_id"]
    detail = client.get("/v1/conversations/" + str(cid)).json()
    assert detail["answer_preferences"]["state"] == "asked"
    selected = terminal(
        client, client.post("/v1/chat", json=request("Quick answer", conversation_id=cid)).json()
    )
    assert selected["state"] == "finished" and selected["answer_preferences"]["state"] == "resolved"
    assert selected["answer_preferences"]["profile"]["length"] == "brief"
    assert len(api.calls) == 1 and "Teach me Django." in api.calls[-1][1][-1]["content"]
    later = terminal(
        client, client.post("/v1/chat", json=request("Teach me Rust.", conversation_id=cid)).json()
    )
    assert later["text"] != QUESTION_TEXT and len(api.calls) == 2
    assert store.rows("SELECT * FROM memories") == []


def test_preference_editor_creates_owned_chat_and_changes_defaults_only_when_opted_in(bridge):
    from local_foundry.answer_preferences import DEFAULT_PROFILE

    service, api, store, client, info, payload, changed, indicator = bridge
    before = client.get("/v1/preferences").json()
    selected = dict(DEFAULT_PROFILE, style="concise", length="brief")
    response = client.post(
        "/v1/preferences", json={"conversation_id": None, "profile": selected, "use_for_new_chats": False}
    )
    assert response.status_code == 200
    owned = response.json()
    assert owned["conversation_id"] > 0
    assert client.get("/v1/preferences").json() == before
    assert client.get("/v1/conversations/" + str(owned["conversation_id"]) + "/preferences").json() == owned
    job = terminal(
        client,
        client.post(
            "/v1/chat", json=request("My first message", conversation_id=owned["conversation_id"])
        ).json(),
    )
    assert (
        client.get("/v1/conversations/" + str(job["conversation_id"])).json()["title"] == "My first message"
    )
    assert (
        client.post(
            "/v1/preferences",
            json={
                "conversation_id": owned["conversation_id"],
                "profile": selected,
                "use_for_new_chats": True,
            },
        ).status_code
        == 200
    )
    next_job = terminal(client, client.post("/v1/chat", json=request("Teach me Go.")).json())
    assert next_job["answer_preferences"]["profile"]["style"] == "concise"
    assert next_job["answer_preferences"]["state"] == "resolved"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"profile": {"style": "deep"}},
        {"profile": None},
        {
            "profile": {
                "style": "guided",
                "length": "normal",
                "level": "general",
                "examples": True,
                "visuals": True,
            },
            "conversation_id": True,
        },
        {
            "profile": {
                "style": "guided",
                "length": "normal",
                "level": "general",
                "examples": True,
                "visuals": True,
            },
            "use_for_new_chats": "yes",
        },
        {
            "profile": {
                "style": "guided",
                "length": "normal",
                "level": "general",
                "examples": True,
                "visuals": True,
            },
            "token": "unsupported",
        },
    ],
)
def test_invalid_preference_writes_never_create_chats_or_defaults(bridge, body):
    service, api, store, client, info, payload, changed, indicator = bridge
    assert client.post("/v1/preferences", json=body).status_code == 400
    assert store.rows("SELECT * FROM conversations") == []
    assert store.setting("answer_preferences:default") is None


def test_preferences_cannot_change_during_a_task(bridge):
    from local_foundry.answer_preferences import DEFAULT_PROFILE

    service, api, store, client, info, payload, changed, indicator = bridge
    api.waiting = True
    accepted = client.post("/v1/chat", json=request()).json()
    assert api.started.wait(1)
    assert (
        client.post(
            "/v1/preferences",
            json={"conversation_id": accepted["conversation_id"], "profile": DEFAULT_PROFILE},
        ).status_code
        == 409
    )


def test_work_detail_keeps_exact_result_when_a_later_chat_reply_exists(bridge):
    from tests.test_work_tasks import DraftAPI

    service, api, store, client, info, payload, changed, indicator = bridge
    service.replace_api(DraftAPI())
    job = terminal(client, client.post("/v1/chat", json=request("Write a draft", mode="work")).json())
    cid = job["conversation_id"]
    store.message(cid, "assistant", "A later ordinary chat reply")
    detail = client.get("/v1/conversations/" + str(cid)).json()
    assert detail["work"]["saved"] and detail["work"]["state"] == "finished"
    assert detail["work"]["result_text"] == job["text"]
    assert "A later ordinary chat reply" not in detail["work"]["result_text"]


def test_maximum_valid_plan_title_keeps_saved_work_result_available(bridge):
    from tests.test_work_tasks import DraftAPI

    class LongTitleDraftAPI(DraftAPI):
        def structured(self, *args, **kwargs):
            return {"steps": [{"title": "X" * 100, "instruction": "Write a short draft."}]}

    service, api, store, client, info, payload, changed, indicator = bridge
    service.replace_api(LongTitleDraftAPI())
    job = terminal(client, client.post("/v1/chat", json=request("Write a draft", mode="work")).json())
    assert job["state"] == "finished"
    assert any(step["title"] == "Draft: " + "X" * 100 for step in job["steps"])
    store.message(job["conversation_id"], "assistant", "A later ordinary chat reply")
    work = client.get("/v1/conversations/" + str(job["conversation_id"])).json()["work"]
    assert work["saved"] and work["result_text"] == job["text"]


def test_desktop_work_detail_uses_verified_message_id_and_current_steps(bridge):
    service, api, store, client, info, payload, changed, indicator = bridge
    cid = store.conversation("Desktop work")
    message = store.message(cid, "assistant", "The exact desktop Work result")
    steps = [{"title": "Draft", "state": "finished"}, {"title": "Save the result", "state": "finished"}]
    store.set_setting("work_steps:" + str(cid), {"message_id": message, "steps": steps, "state": "finished"})
    store.set_setting("work_result_message:" + str(cid), message)
    store.message(cid, "assistant", "An unrelated later answer")
    detail = client.get("/v1/conversations/" + str(cid)).json()
    assert detail["work"]["saved"] and detail["work"]["result_text"] == "The exact desktop Work result"
    current = store.begin_response(cid)
    store.set_setting(
        "work_steps:" + str(cid),
        {"message_id": current, "steps": [{"title": "Make a plan", "state": "working"}], "state": "working"},
    )
    updated = client.get("/v1/conversations/" + str(cid)).json()["work"]
    assert not updated["saved"] and updated["result_text"] == "" and updated["state"] == "working"


# Test exercises all-interface address handling; this is not a listener configuration.
@pytest.mark.parametrize("host", ["0.0.0.0", "8.8.8.8", "example.com", "::1", "224.0.0.1"])  # noqa: S104
def test_public_unspecified_and_hostname_listeners_are_refused(bridge, host):
    service, api, store, client, info, payload, changed, indicator = bridge
    service.stop()
    with pytest.raises(ValueError):
        service.start(host, 0)
