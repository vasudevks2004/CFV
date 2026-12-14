"""Fixed provider requests and account/data validation, independent of Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from local_foundry.events import Cancellation
from local_foundry.plugin_catalog import Connection, PluginError, _Credentials

if TYPE_CHECKING:
    from local_foundry.plugins import PluginManager

Request = tuple[str, str, dict | None, dict | None]
IDENTITIES = {
    "github": ("GET", "https://api.github.com/user", "login", "id"),
    "notion": ("GET", "https://api.notion.com/v1/users/me", "name", "id"),
    "slack": ("POST", "https://slack.com/api/auth.test", "team", "team_id"),
    "todoist": ("GET", "https://api.todoist.com/api/v1/user", "full_name", "id"),
}


def identity_request(provider: str, credentials: _Credentials) -> Request:
    if provider in IDENTITIES:
        method, url, _display, _identifier = IDENTITIES[provider]
        return method, url, None, None
    if provider == "linear":
        return "POST", "https://api.linear.app/graphql", {"query": "query { viewer { id name } }"}, None
    return "GET", credentials.endpoint, None, {"select": "*", "limit": "1"}


def identity_account(self: PluginManager, provider: str, data: dict | list, credentials: _Credentials) -> str:
    if provider in IDENTITIES:
        _method, _url, display, identifier = IDENTITIES[provider]
        return self._identity(data, display, identifier)
    if provider == "linear":
        envelope = data.get("data") if isinstance(data, dict) else None
        viewer = envelope.get("viewer") if isinstance(envelope, dict) else None
        return self._identity(viewer, "name", "id")
    if not isinstance(data, list):
        raise PluginError("Supabase returned an unexpected table response.")
    parts = urlsplit(credentials.endpoint)
    project = parts.hostname.split(".")[0] if parts.hostname else "Project"
    return f"{project} · {parts.path.rsplit('/', 1)[-1]}"


def connect(
    self: PluginManager,
    provider: str,
    token: str,
    endpoint: str,
    api_key: str,
    cancel: Cancellation | None,
) -> Connection:
    with self._lock:
        self.disconnect(provider, forget=False)
        generation = self._generation[provider]
    credentials = self._prepare(provider, token, endpoint, api_key)
    method, url, body, params = identity_request(provider, credentials)
    data = self._request(provider, credentials, method, url, body=body, params=params, cancel=cancel)
    account = identity_account(self, provider, data, credentials)
    if cancel:
        cancel.check()
    connection = Connection(provider, self._redact_text(account, credentials)[:100])
    with self._lock:
        if self._generation.get(provider) != generation:
            raise PluginError("Connection was canceled. Connect the app again when ready.")
        self._credentials[provider] = credentials
        self._connections[provider] = connection
    return connection


def read_request(provider: str, credentials: _Credentials) -> Request:
    if provider == "github":
        return "GET", "https://api.github.com/user/repos", None, {"per_page": "30", "sort": "updated"}
    if provider == "notion":
        body = {
            "page_size": 30,
            "filter": {"property": "object", "value": "page"},
            "sort": {"direction": "descending", "timestamp": "last_edited_time"},
        }
        return "POST", "https://api.notion.com/v1/search", body, None
    if provider == "slack":
        params = {"limit": "30", "exclude_archived": "true", "types": "public_channel"}
        return "GET", "https://slack.com/api/conversations.list", None, params
    if provider == "linear":
        query = (
            "query { viewer { assignedIssues(first: 30) { nodes { id "
            "identifier title url state { name } } } } }"
        )
        return "POST", "https://api.linear.app/graphql", {"query": query}, None
    if provider == "todoist":
        return "GET", "https://api.todoist.com/api/v1/tasks", None, {"limit": "30"}
    return "GET", credentials.endpoint, None, {"select": "*", "limit": "30"}


def valid_read(provider: str, data: dict | list) -> bool:
    if provider in {"github", "supabase"}:
        return isinstance(data, list)
    if provider in {"notion", "todoist"}:
        return isinstance(data, dict) and isinstance(data.get("results"), list)
    if provider == "slack":
        return isinstance(data, dict) and isinstance(data.get("channels"), list)
    try:
        return isinstance(data, dict) and isinstance(data["data"]["viewer"]["assignedIssues"]["nodes"], list)
    except (KeyError, TypeError):
        return False


def read(self: PluginManager, provider: str, cancel: Cancellation | None) -> dict | list:
    self._spec(provider)
    with self._lock:
        credentials = self._credentials.get(provider)
        generation = self._generation.get(provider)
    if credentials is None:
        raise PluginError("Connect this app before loading data.")
    method, url, body, params = read_request(provider, credentials)
    data = self._request(provider, credentials, method, url, body=body, params=params, cancel=cancel)
    if not valid_read(provider, data):
        raise PluginError("The app returned an unexpected data response.")
    if cancel:
        cancel.check()
    with self._lock:
        if self._generation.get(provider) != generation:
            raise PluginError("This app was disconnected. Connect again to load data.")
    return self._redact(data, credentials)
