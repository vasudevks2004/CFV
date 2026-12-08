"""Real HTTP request contracts against in-process provider fixtures, never live accounts."""

import json

import httpx
import pytest

from local_foundry.events import Cancellation, Cancelled
from local_foundry.plugins import CATALOG, MAX_RESPONSE_BYTES, PluginAccessError, PluginError, PluginManager

# Non-secret deterministic credential fixture used to test rejection and redaction.
TOKEN = "fixture-token-do-not-persist"  # noqa: S105
PUBLISHABLE_KEY = "sb_publishable_fixture_key"
TABLE_URL = "https://fixture-project.supabase.co/rest/v1/todos"

CASES = [
    (
        "github",
        "GET",
        "https://api.github.com/user",
        {"id": 1, "login": "fixture-user"},
        "GET",
        "https://api.github.com/user/repos",
        [{"id": 7, "full_name": "fixture/project"}],
    ),
    (
        "notion",
        "GET",
        "https://api.notion.com/v1/users/me",
        {"id": "bot-1", "name": "Fixture Notion"},
        "POST",
        "https://api.notion.com/v1/search",
        {"object": "list", "results": [{"id": "page-1"}]},
    ),
    (
        "slack",
        "POST",
        "https://slack.com/api/auth.test",
        {"ok": True, "team": "Fixture Slack", "team_id": "T1", "user_id": "U1"},
        "GET",
        "https://slack.com/api/conversations.list",
        {"ok": True, "channels": [{"id": "C1", "name": "general"}]},
    ),
    (
        "linear",
        "POST",
        "https://api.linear.app/graphql",
        {"data": {"viewer": {"id": "L1", "name": "Fixture Linear"}}},
        "POST",
        "https://api.linear.app/graphql",
        {
            "data": {
                "viewer": {
                    "assignedIssues": {"nodes": [{"id": "I1", "identifier": "DEMO-1", "title": "A task"}]}
                }
            }
        },
    ),
    (
        "todoist",
        "GET",
        "https://api.todoist.com/api/v1/user",
        {"id": "D1", "full_name": "Fixture Todoist"},
        "GET",
        "https://api.todoist.com/api/v1/tasks",
        {"results": [{"id": "task-1", "content": "Review fixture"}]},
    ),
    ("supabase", "GET", TABLE_URL, [], "GET", TABLE_URL, [{"id": 2, "title": "A row"}]),
]


def connect(manager, provider="github", cancel=None):
    return manager.connect(
        provider,
        "" if provider == "supabase" else TOKEN,
        endpoint=TABLE_URL if provider == "supabase" else "",
        api_key=PUBLISHABLE_KEY if provider == "supabase" else "",
        cancel=cancel,
    )


@pytest.mark.parametrize("provider,verify_method,verify_url,identity,read_method,read_url,data", CASES)
def test_provider_connect_and_read_contract(
    provider, verify_method, verify_url, identity, read_method, read_url, data
):
    requests = []
    indicators = []

    def handler(request):
        requests.append(request)
        expected_method, expected_url = (
            (verify_method, verify_url) if len(requests) == 1 else (read_method, read_url)
        )
        assert request.method == expected_method
        assert str(request.url.copy_with(query=None)) == expected_url
        if provider == "supabase":
            assert request.headers["apikey"] == PUBLISHABLE_KEY
            assert "authorization" not in request.headers
            assert request.url.params["limit"] == ("1" if len(requests) == 1 else "30")
        else:
            assert request.headers["authorization"] == (TOKEN if provider == "linear" else f"Bearer {TOKEN}")
        assert TOKEN not in str(request.url)
        if request.method == "POST":
            body = json.loads(request.content or b"{}")
            assert TOKEN not in json.dumps(body)
            assert "mutation" not in body.get("query", "").lower()
        if provider == "github":
            assert request.headers["X-GitHub-Api-Version"] == "2026-03-10"
        if provider == "notion":
            assert request.headers["Notion-Version"] == "2026-03-11"
        return httpx.Response(200, json=identity if len(requests) == 1 else data)

    manager = PluginManager(indicators.append, transport=httpx.MockTransport(handler))
    result = connect(manager, provider)
    assert result.provider == provider
    assert result.account
    assert TOKEN not in repr(result)
    assert manager.snapshot()[provider] == result
    assert manager.read(provider) == data
    assert len(requests) == 2
    assert indicators[-1] == "OFFLINE · local processing"
    assert sum(text.startswith("ONLINE") for text in indicators) == 2
    manager.disconnect(provider)
    assert manager.connection(provider) is None
    assert manager.snapshot() == {}
    assert provider not in manager._credentials
    with pytest.raises(PluginError, match="Connect this app"):
        manager.read(provider)
    assert len(requests) == 2


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_failed_verification_does_not_leave_connected_state_or_echo_secrets(status):
    manager = PluginManager(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text=f"sensitive response contains {TOKEN}")
        )
    )
    with pytest.raises(PluginError) as error:
        connect(manager)
    assert TOKEN not in str(error.value)
    assert "sensitive response" not in str(error.value)
    assert manager.snapshot() == {}
    assert not manager._credentials


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_read_auth_failures_disconnect_but_transient_errors_keep_account(status):
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        return (
            httpx.Response(200, json={"id": 1, "login": "fixture"}) if count == 1 else httpx.Response(status)
        )

    manager = PluginManager(transport=httpx.MockTransport(handler))
    connect(manager)
    with pytest.raises(PluginError) as error:
        manager.read("github")
    if status in (401, 403):
        assert isinstance(error.value, PluginAccessError)
        assert manager.connection("github") is None
        assert not manager._credentials
    else:
        assert manager.connection("github") is not None


@pytest.mark.parametrize("code", ["invalid_auth", "token_revoked", "token_expired", "account_inactive"])
def test_slack_semantic_auth_failure_clears_credentials(code):
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        return httpx.Response(
            200,
            json={"ok": True, "team_id": "T1", "team": "Fixture"}
            if count == 1
            else {"ok": False, "error": code},
        )

    manager = PluginManager(transport=httpx.MockTransport(handler))
    connect(manager, "slack")
    with pytest.raises(PluginAccessError):
        manager.read("slack")
    assert manager.connection("slack") is None
    assert not manager._credentials


def test_slack_missing_scope_and_linear_graphql_errors_are_not_success_or_raw_error_echo():
    for provider, payload in [
        ("slack", {"ok": False, "error": "missing_scope", "needed": TOKEN}),
        ("linear", {"data": {"viewer": {"id": "1", "name": "fixture"}}, "errors": [{"message": TOKEN}]}),
    ]:
        manager = PluginManager(
            # The fixture callback completes before this loop advances.
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))  # noqa: B023
        )
        with pytest.raises(PluginError) as error:
            connect(manager, provider)
        assert TOKEN not in str(error.value)
        assert manager.snapshot() == {}


@pytest.mark.parametrize("payload", [None, "string", {}, {"data": None}, {"data": {"viewer": None}}])
def test_malformed_linear_identity_never_marks_connected(payload):
    manager = PluginManager(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))
    with pytest.raises(PluginError):
        connect(manager, "linear")
    assert not manager.snapshot()


def test_redirect_never_forwards_token_to_another_host():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(302, headers={"Location": f"https://example.invalid/?token={TOKEN}"})

    manager = PluginManager(transport=httpx.MockTransport(handler))
    with pytest.raises(PluginError, match="redirected") as error:
        connect(manager)
    assert TOKEN not in str(error.value)
    assert len(requests) == 1
    assert requests[0].url.host == "api.github.com"


def test_transport_error_is_safe_and_offline_indicator_is_restored():
    indicators = []

    def handler(request):
        raise httpx.ConnectError(f"network error {TOKEN}", request=request)

    manager = PluginManager(indicators.append, transport=httpx.MockTransport(handler))
    with pytest.raises(PluginError, match="Could not reach GitHub") as error:
        connect(manager)
    assert TOKEN not in str(error.value)
    assert indicators[-1] == "OFFLINE · local processing"
    assert not manager.snapshot()


def test_pre_canceled_connection_never_sends_request():
    cancel = Cancellation()
    cancel.stop()

    def handler(request):
        pytest.fail("A canceled operation must not send credentials")

    manager = PluginManager(transport=httpx.MockTransport(handler))
    with pytest.raises(Cancelled):
        connect(manager, cancel=cancel)
    assert not manager.snapshot()


def test_cancel_after_response_does_not_commit_connection_and_removes_close_callback():
    cancel = Cancellation()
    indicators = []

    def handler(request):
        cancel.stop()
        return httpx.Response(200, json={"id": 1, "login": "fixture"})

    manager = PluginManager(indicators.append, transport=httpx.MockTransport(handler))
    with pytest.raises(Cancelled):
        connect(manager, cancel=cancel)
    assert not manager.snapshot()
    assert not cancel._callbacks
    assert indicators[-1] == "OFFLINE · local processing"


def test_disconnect_during_connect_cannot_restore_stale_credentials():
    def handler(request):
        manager.disconnect("github")
        return httpx.Response(200, json={"id": 1, "login": "fixture"})

    manager = PluginManager(transport=httpx.MockTransport(handler))
    with pytest.raises(PluginError, match="canceled"):
        connect(manager)
    assert not manager.snapshot()
    assert not manager._credentials


def test_cancel_mid_stream_never_returns_partial_data_or_leaks_callback():
    cancel = Cancellation()
    count = 0

    class SlowResponse(httpx.SyncByteStream):
        def __iter__(self):
            yield b'[{"name":"first"},'
            cancel.stop()
            yield b'{"name":"second"}]'

    def handler(request):
        nonlocal count
        count += 1
        return (
            httpx.Response(200, json={"id": 1, "login": "fixture"})
            if count == 1
            else httpx.Response(200, stream=SlowResponse())
        )

    manager = PluginManager(transport=httpx.MockTransport(handler))
    connect(manager)
    with pytest.raises(Cancelled):
        manager.read("github", cancel=cancel)
    assert not cancel._callbacks
    assert manager.connection("github") is not None


def test_oversized_and_invalid_json_responses_are_refused_without_raw_content():
    for content in [b"x" * (MAX_RESPONSE_BYTES + 1), f"not json {TOKEN}".encode()]:
        manager = PluginManager(
            # The fixture callback completes before this loop advances.
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=content))  # noqa: B023
        )
        with pytest.raises(PluginError) as error:
            connect(manager)
        assert TOKEN not in str(error.value)
        assert not manager.snapshot()


def test_provider_data_drops_credential_fields_and_exact_secret_echoes():
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        return httpx.Response(
            200,
            json={"id": 1, "login": "fixture"}
            if count == 1
            else [
                {
                    "name": "Repository",
                    "access_token": "not-for-the-chat",
                    "api_key": "hidden",
                    "nested": {"authorization": "hidden", "description": f"accidental echo: {TOKEN}"},
                }
            ],
        )

    manager = PluginManager(transport=httpx.MockTransport(handler))
    connect(manager)
    result = manager.read("github")
    assert result == [
        {"name": "Repository", "nested": {"description": "accidental echo: [credential removed]"}}
    ]
    assert TOKEN not in json.dumps(result)


@pytest.mark.parametrize(
    "url",
    [
        "http://fixture.supabase.co/rest/v1/tasks",
        "https://fixture.supabase.co.evil.invalid/rest/v1/tasks",
        "https://user:password@fixture.supabase.co/rest/v1/tasks",
        "https://fixture.supabase.co:444/rest/v1/tasks",
        "https://fixture.supabase.co/rest/v1/rpc/function",
        "https://fixture.supabase.co/rest/v1/tasks?limit=10000",
        "https://fixture.supabase.co/rest/v1/tasks#fragment",
        "https://fixture.supabase.co/rest/v1/%2e%2e",
        "https://fixture.supabase.co\n/rest/v1/tasks",
    ],
)
def test_supabase_rejects_urls_outside_one_project_table(url):
    manager = PluginManager(
        transport=httpx.MockTransport(lambda request: pytest.fail("Invalid endpoint must not be contacted"))
    )
    with pytest.raises(PluginError):
        manager.connect("supabase", "", endpoint=url, api_key=PUBLISHABLE_KEY)


@pytest.mark.parametrize(
    "key", ["sb_secret_fixture", "service-role-key", "eyJhbGciOiJIUzI1NiJ9.payload.signature"]
)
def test_supabase_rejects_secret_keys_before_network(key):
    manager = PluginManager(
        transport=httpx.MockTransport(lambda request: pytest.fail("Privileged key must not be sent"))
    )
    with pytest.raises(PluginError, match="publishable"):
        manager.connect("supabase", "", endpoint=TABLE_URL, api_key=key)


@pytest.mark.parametrize("provider", [item.id for item in CATALOG if item.id != "supabase"])
def test_fixed_provider_does_not_allow_custom_endpoint(provider):
    manager = PluginManager(
        transport=httpx.MockTransport(lambda request: pytest.fail("Custom host must not be contacted"))
    )
    with pytest.raises(PluginError, match="built-in endpoint"):
        manager.connect(provider, TOKEN, endpoint="https://example.invalid")


def test_unknown_provider_invalid_header_and_close_clear_all_state():
    manager = PluginManager(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"id": 1, "login": "fixture"}))
    )
    with pytest.raises(PluginError, match="supported app"):
        manager.connect("custom", TOKEN)
    with pytest.raises(PluginError, match="valid access token"):
        manager.connect("github", "one\r\nInjected: header")
    connect(manager)
    manager.close()
    assert not manager.snapshot()
    assert not manager._credentials
