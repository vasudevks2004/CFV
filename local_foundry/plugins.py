"""Explicit, session-only app connections with fixed read operations.

No provider is contacted at startup. The caller must invoke connect/read from a
user action; credentials never enter the store, task events, or returned data.
"""

import base64
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock
from typing import cast
from urllib.parse import urlsplit

import httpx

from local_foundry.credential_vault import CredentialVault
from local_foundry.events import Cancellation, Cancelled
from local_foundry.security import PolicyError

MAX_CREDENTIAL_CHARS = 8192
LAST_ASCII_WHITESPACE_CODEPOINT = 32
FIRST_NON_PRINTABLE_ASCII_CODEPOINT = 127
JWT_SEPARATOR_COUNT = 2
HTTP_SUCCESS_MIN = 200
HTTP_SUCCESS_LIMIT = 300
HTTP_RATE_LIMIT_STATUS = 429


@dataclass(frozen=True)
class PluginSpec:
    id: str
    name: str
    description: str
    category: str
    token_placeholder: str
    setup_url: str
    capabilities: tuple[str, ...]
    read_label: str
    help_text: str
    requires_endpoint: bool = False


CATALOG = (
    PluginSpec(
        "github",
        "GitHub",
        "Bring your repositories into your workspace.",
        "Development",
        "GitHub personal access token",
        "https://github.com/settings/personal-access-tokens",
        ("Verify your account", "List up to 30 accessible repositories"),
        "Load repositories",
        (
            "Use a fine-grained token with read access to repository "
            "metadata. Select only the repositories you need."
        ),
    ),
    PluginSpec(
        "notion",
        "Notion",
        "Find pages shared with your Notion connection.",
        "Knowledge",
        "Notion internal integration token",
        "https://www.notion.so/profile/integrations",
        ("Verify your connection", "Find up to 30 shared pages"),
        "Load shared pages",
        "Create an internal integration with Read content access, then add it to the pages you want to use.",
    ),
    PluginSpec(
        "slack",
        "Slack",
        "See the public channels your token can access.",
        "Communication",
        "Slack bot or user OAuth token",
        "https://api.slack.com/apps",
        ("Verify your workspace", "List up to 30 public channels"),
        "Load channels",
        "Use a bot or user token with channels:read. Private channels and message sending are not enabled.",
    ),
    PluginSpec(
        "linear",
        "Linear",
        "Keep your assigned issues close to your work.",
        "Productivity",
        "Linear personal API key",
        "https://linear.app/settings/api",
        ("Verify your account", "List up to 30 assigned issues"),
        "Load assigned issues",
        "Create a personal API key with Read permissions and access only to the teams you need.",
    ),
    PluginSpec(
        "todoist",
        "Todoist",
        "Bring your active tasks into view.",
        "Productivity",
        "Todoist personal API token",
        "https://app.todoist.com/app/settings/integrations/developer",
        ("Verify your account", "List up to 30 active tasks"),
        "Load active tasks",
        "Copy your personal API token from Todoist Settings → Integrations → Developer.",
    ),
    PluginSpec(
        "supabase",
        "Supabase",
        "Read rows from an existing project table.",
        "Development",
        "Optional signed-in user access token",
        "https://supabase.com/dashboard",
        ("Check access to one table", "Read up to 30 rows"),
        "Load table rows",
        (
            "Enter the table REST URL and a publishable key. The table needs "
            "SELECT grants and appropriate row-level security. An empty "
            "result can mean no rows are visible."
        ),
        True,
    ),
)
SPECS = {spec.id: spec for spec in CATALOG}
MAX_RESPONSE_BYTES = 2**21


@dataclass(frozen=True)
class Connection:
    provider: str
    account: str


@dataclass(frozen=True)
class _Credentials:
    token: str = field(repr=False)
    endpoint: str = ""
    api_key: str = field(default="", repr=False)


class PluginError(PolicyError):
    """A safe, user-facing error without server text, URLs or credentials."""


class PluginAccessError(PluginError):
    """The previously connected credentials no longer authorize this app."""


class PluginManager:
    def __init__(
        self,
        indicator: Callable[[str], None] | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        vault: CredentialVault | None = None,
    ) -> None:
        self.indicator = indicator or (lambda text: None)
        self._transport = transport
        self._connections: dict[str, Connection] = {}
        self._credentials: dict[str, _Credentials] = {}
        self._generation: dict[str, int] = {}
        self._lock = RLock()
        self.vault = vault

    def saved(self, provider: str) -> bool:
        self._spec(provider)
        return bool(self.vault and self.vault.available(provider))

    def remember(self, provider: str) -> None:
        with self._lock:
            credentials = self._credentials.get(provider)
            if not self.vault or credentials is None:
                raise PluginError("Connect and verify this account before saving it.")
            try:
                self.vault.save(
                    provider,
                    {
                        "token": credentials.token,
                        "endpoint": credentials.endpoint,
                        "api_key": credentials.api_key,
                    },
                )
            except (OSError, ValueError):
                raise PluginError(
                    "Windows could not protect this saved connection. The current session still works."
                ) from None

    def reconnect(self, provider: str, cancel: Cancellation | None = None) -> Connection:
        if not self.vault:
            raise PluginError("This connection has not been saved.")
        try:
            values = self.vault.load(provider)
        except (OSError, ValueError):
            raise PluginError("The saved connection could not be unlocked. Enter a fresh token.") from None
        connection = self.connect(provider, cancel=cancel, **values)
        self.remember(provider)
        return connection

    def connection(self, provider: str) -> Connection | None:
        self._spec(provider)
        with self._lock:
            return self._connections.get(provider)

    def snapshot(self) -> dict[str, Connection]:
        with self._lock:
            return dict(self._connections)

    def disconnect(self, provider: str, *, forget: bool = True) -> None:
        self._spec(provider)
        with self._lock:
            self._generation[provider] = self._generation.get(provider, 0) + 1
            self._connections.pop(provider, None)
            self._credentials.pop(provider, None)
            if self.vault and forget:
                self.vault.delete(provider)

    def close(self) -> None:
        with self._lock:
            for provider in SPECS:
                self._generation[provider] = self._generation.get(provider, 0) + 1
            self._connections.clear()
            self._credentials.clear()

    @staticmethod
    def _spec(provider: str) -> PluginSpec:
        if provider not in SPECS:
            raise PluginError("Choose a supported app from Plugins.")
        return SPECS[provider]

    @staticmethod
    def _secret(value: str, *, required: bool) -> str:
        value = value.strip()
        if (
            (required and not value)
            or len(value) > MAX_CREDENTIAL_CHARS
            or any(
                ord(c) <= LAST_ASCII_WHITESPACE_CODEPOINT or ord(c) >= FIRST_NON_PRINTABLE_ASCII_CODEPOINT
                for c in value
            )
        ):
            raise PluginError("Enter a valid access token without spaces or line breaks.")
        return value

    @staticmethod
    def _supabase_endpoint(endpoint: str) -> str:
        try:
            parts = urlsplit(endpoint)
            valid = (
                not any(
                    ord(c) <= LAST_ASCII_WHITESPACE_CODEPOINT or ord(c) >= FIRST_NON_PRINTABLE_ASCII_CODEPOINT
                    for c in endpoint
                )
                and parts.scheme == "https"
                and not parts.username
                and not parts.password
                and parts.port in (None, 443)
                and not parts.query
                and not parts.fragment
                and bool(
                    re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.supabase\.co", parts.hostname or "")
                )
                and bool(re.fullmatch(r"/rest/v1/[A-Za-z_][A-Za-z0-9_]*", parts.path))
            )
        except ValueError:
            valid = False
        if not valid:
            raise PluginError(
                "Enter a table URL like https://project-ref.supabase.co/rest/v1/table_name, without a query."
            )
        return endpoint

    def _prepare(self, provider: str, token: str, endpoint: str, api_key: str) -> _Credentials:
        self._spec(provider)
        token = self._secret(token, required=provider != "supabase")
        if provider != "supabase":
            if endpoint or api_key:
                raise PluginError(
                    "This app uses its built-in endpoint; extra URLs and keys are not accepted."
                )
            return _Credentials(token)
        endpoint = self._supabase_endpoint(endpoint.strip())
        api_key = self._secret(api_key, required=True)
        if not re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]+", api_key):
            raise PluginError(
                "Use a Supabase publishable key. Secret and service-role keys are not accepted."
            )
        if token.startswith("sb_secret_"):
            raise PluginError("Use a signed-in user token, not a Supabase secret key.")
        if token.count(".") == JWT_SEPARATOR_COUNT:
            try:
                payload = token.split(".")[1]
                claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            except (ValueError, UnicodeError):
                raise PluginError("Enter a valid signed-in user access token.") from None
            if not isinstance(claims, dict) or claims.get("role") != "authenticated":
                raise PluginError(
                    "Use an authenticated user token. Privileged database tokens are not accepted."
                )
        elif token:
            raise PluginError("Enter a signed-in user's JWT access token, or leave it blank.")
        return _Credentials(token, endpoint, api_key)

    def connect(
        self,
        provider: str,
        token: str,
        endpoint: str = "",
        api_key: str = "",
        cancel: Cancellation | None = None,
    ) -> Connection:
        with self._lock:
            self.disconnect(provider, forget=False)
            generation = self._generation[provider]
        credentials = self._prepare(provider, token, endpoint, api_key)
        if provider == "github":
            data = self._request(provider, credentials, "GET", "https://api.github.com/user", cancel=cancel)
            account = self._identity(data, "login", "id")
        elif provider == "notion":
            data = self._request(
                provider, credentials, "GET", "https://api.notion.com/v1/users/me", cancel=cancel
            )
            account = self._identity(data, "name", "id")
        elif provider == "slack":
            data = self._request(
                provider, credentials, "POST", "https://slack.com/api/auth.test", cancel=cancel
            )
            account = self._identity(data, "team", "team_id")
        elif provider == "linear":
            data = self._request(
                provider,
                credentials,
                "POST",
                "https://api.linear.app/graphql",
                body={"query": "query { viewer { id name } }"},
                cancel=cancel,
            )
            envelope = data.get("data") if isinstance(data, dict) else None
            viewer = envelope.get("viewer") if isinstance(envelope, dict) else None
            account = self._identity(viewer, "name", "id")
        elif provider == "todoist":
            data = self._request(
                provider, credentials, "GET", "https://api.todoist.com/api/v1/user", cancel=cancel
            )
            account = self._identity(data, "full_name", "id")
        else:
            data = self._request(
                provider,
                credentials,
                "GET",
                credentials.endpoint,
                params={"select": "*", "limit": "1"},
                cancel=cancel,
            )
            if not isinstance(data, list):
                raise PluginError("Supabase returned an unexpected table response.")
            parts = urlsplit(credentials.endpoint)
            account = (
                f"{(parts.hostname.split('.')[0] if parts.hostname else 'Project')}"
                " · "
                f"{parts.path.rsplit('/', 1)[-1]}"
            )
        if cancel:
            cancel.check()
        connection = Connection(provider, self._redact_text(account, credentials)[:100])
        with self._lock:
            if self._generation.get(provider) != generation:
                raise PluginError("Connection was canceled. Connect the app again when ready.")
            self._credentials[provider] = credentials
            self._connections[provider] = connection
        return connection

    @staticmethod
    def _identity(data: object, display: str, identifier: str) -> str:
        if (
            not isinstance(data, dict)
            or not isinstance(data.get(identifier), (str, int))
            or not data[identifier]
        ):
            raise PluginError("The app did not return a valid account identity.")
        value = data.get(display) or str(data[identifier])
        if not isinstance(value, str):
            raise PluginError("The app did not return a valid account identity.")
        return value

    def read(self, provider: str, cancel: Cancellation | None = None) -> dict | list:
        self._spec(provider)
        with self._lock:
            credentials = self._credentials.get(provider)
            generation = self._generation.get(provider)
        if credentials is None:
            raise PluginError("Connect this app before loading data.")
        if provider == "github":
            data = self._request(
                provider,
                credentials,
                "GET",
                "https://api.github.com/user/repos",
                params={"per_page": "30", "sort": "updated"},
                cancel=cancel,
            )
            valid = isinstance(data, list)
        elif provider == "notion":
            data = self._request(
                provider,
                credentials,
                "POST",
                "https://api.notion.com/v1/search",
                body={
                    "page_size": 30,
                    "filter": {"property": "object", "value": "page"},
                    "sort": {"direction": "descending", "timestamp": "last_edited_time"},
                },
                cancel=cancel,
            )
            valid = isinstance(data, dict) and isinstance(data.get("results"), list)
        elif provider == "slack":
            data = self._request(
                provider,
                credentials,
                "GET",
                "https://slack.com/api/conversations.list",
                params={"limit": "30", "exclude_archived": "true", "types": "public_channel"},
                cancel=cancel,
            )
            valid = isinstance(data, dict) and isinstance(data.get("channels"), list)
        elif provider == "linear":
            data = self._request(
                provider,
                credentials,
                "POST",
                "https://api.linear.app/graphql",
                body={
                    "query": (
                        "query { viewer { assignedIssues(first: 30) { nodes { id "
                        "identifier title url state { name } } } } }"
                    )
                },
                cancel=cancel,
            )
            try:
                valid = isinstance(data, dict) and isinstance(
                    data["data"]["viewer"]["assignedIssues"]["nodes"], list
                )
            except (KeyError, TypeError):
                valid = False
        elif provider == "todoist":
            data = self._request(
                provider,
                credentials,
                "GET",
                "https://api.todoist.com/api/v1/tasks",
                params={"limit": "30"},
                cancel=cancel,
            )
            valid = isinstance(data, dict) and isinstance(data.get("results"), list)
        else:
            data = self._request(
                provider,
                credentials,
                "GET",
                credentials.endpoint,
                params={"select": "*", "limit": "30"},
                cancel=cancel,
            )
            valid = isinstance(data, list)
        if not valid:
            raise PluginError("The app returned an unexpected data response.")
        if cancel:
            cancel.check()
        with self._lock:
            if self._generation.get(provider) != generation:
                raise PluginError("This app was disconnected. Connect again to load data.")
        return self._redact(data, credentials)

    @staticmethod
    def _redact_text(value: str, credentials: _Credentials) -> str:
        for secret in (credentials.token, credentials.api_key):
            if secret:
                value = value.replace(secret, "[credential removed]")
        return value

    @classmethod
    def _redact(cls, data: dict | list, credentials: _Credentials) -> dict | list:
        # Only ordinary JSON enters the UI. Drop credential-like fields and redact
        # exact credential values even when a misconfigured API echoes headers.
        def clean(value: object) -> object:
            if isinstance(value, dict):
                return {
                    cls._redact_text(str(key), credentials): clean(item)
                    for key, item in value.items()
                    if not re.search(r"token|secret|password|authorization|api.?key", str(key), re.I)
                }
            if isinstance(value, list):
                return [clean(item) for item in value]
            return cls._redact_text(value, credentials) if isinstance(value, str) else value

        return cast(dict | list, clean(data))

    def _request(
        self,
        provider: str,
        credentials: _Credentials,
        method: str,
        url: str,
        *,
        body: dict | None = None,
        params: dict | None = None,
        cancel: Cancellation | None = None,
    ) -> dict | list:
        if cancel:
            cancel.check()
        headers = {"Accept": "application/json"}
        if credentials.token:
            headers["Authorization"] = (
                credentials.token if provider == "linear" else f"Bearer {credentials.token}"
            )
        if provider == "github":
            headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"})
        elif provider == "notion":
            headers["Notion-Version"] = "2026-03-11"
        elif provider == "supabase":
            headers["apikey"] = credentials.api_key
        name = SPECS[provider].name
        self.indicator(f"ONLINE · {name} · requested app data")
        try:
            with httpx.Client(
                trust_env=False, follow_redirects=False, timeout=20, transport=self._transport
            ) as client:
                if cancel:
                    cancel.add(client.close)
                try:
                    with client.stream(method, url, headers=headers, json=body, params=params) as response:
                        if cancel:
                            cancel.check()
                        if response.is_redirect:
                            raise PluginError(
                                f"{name} redirected the request. No credentials were forwarded."
                            )
                        status = response.status_code
                        if not HTTP_SUCCESS_MIN <= status < HTTP_SUCCESS_LIMIT:
                            if status in (401, 403):
                                self.disconnect(provider)
                                raise PluginAccessError(
                                    f"{name}"
                                    " refused access (HTTP "
                                    f"{status}"
                                    "). Check your token and its read permissions."
                                )
                            if status == HTTP_RATE_LIMIT_STATUS:
                                raise PluginError(f"{name} is rate limiting requests. Try again later.")
                            raise PluginError(f"{name} request failed (HTTP {status}). Try again later.")
                        raw = bytearray()
                        for chunk in response.iter_bytes():
                            if cancel:
                                cancel.check()
                            raw.extend(chunk)
                            if len(raw) > MAX_RESPONSE_BYTES:
                                raise PluginError(f"{name} response exceeded the 2 MB limit.")
                        try:
                            data = json.loads(raw)
                        except (ValueError, UnicodeError, RecursionError):
                            raise PluginError(f"{name} did not return a valid JSON response.") from None
                        if not isinstance(data, (dict, list)):
                            raise PluginError(f"{name} returned an unexpected response.")
                        if provider == "slack" and (not isinstance(data, dict) or data.get("ok") is not True):
                            missing_scope = isinstance(data, dict) and data.get("error") == "missing_scope"
                            if isinstance(data, dict) and data.get("error") in {
                                "invalid_auth",
                                "not_authed",
                                "token_revoked",
                                "token_expired",
                                "account_inactive",
                            }:
                                self.disconnect(provider)
                                raise PluginAccessError(
                                    "Slack credentials are no longer valid. Connect the workspace again."
                                )
                            raise PluginError(
                                "Slack needs channels:read permission."
                                if missing_scope
                                else "Slack refused the request. Check the token and workspace access."
                            )
                        if provider == "linear" and isinstance(data, dict) and data.get("errors"):
                            raise PluginError(
                                "Linear could not complete the read query. Check the API key's "
                                "read and team permissions."
                            )
                        if cancel:
                            cancel.check()
                        return data
                finally:
                    if cancel:
                        cancel.remove(client.close)
        except Cancelled:
            raise
        except (httpx.HTTPError, OSError, RuntimeError, ValueError):
            if cancel:
                cancel.check()
            raise PluginError(
                f"Could not reach {name}. Check your internet connection and try again."
            ) from None
        finally:
            self.indicator("OFFLINE · local processing")
