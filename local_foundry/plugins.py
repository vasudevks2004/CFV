"""Session-owned connection state with explicit fixed read operations."""

import re
from collections.abc import Callable
from threading import RLock
from typing import cast

import httpx

from local_foundry import plugin_catalog, plugin_credentials, plugin_operations, plugin_transport
from local_foundry.credential_vault import CredentialVault
from local_foundry.events import Cancellation

# Keep the original public import locations and object identities.
CATALOG = plugin_catalog.CATALOG
SPECS = plugin_catalog.SPECS
MAX_RESPONSE_BYTES = plugin_catalog.MAX_RESPONSE_BYTES
MAX_CREDENTIAL_CHARS = plugin_catalog.MAX_CREDENTIAL_CHARS
LAST_ASCII_WHITESPACE_CODEPOINT = plugin_catalog.LAST_ASCII_WHITESPACE_CODEPOINT
FIRST_NON_PRINTABLE_ASCII_CODEPOINT = plugin_catalog.FIRST_NON_PRINTABLE_ASCII_CODEPOINT
JWT_SEPARATOR_COUNT = plugin_catalog.JWT_SEPARATOR_COUNT
HTTP_SUCCESS_MIN = plugin_catalog.HTTP_SUCCESS_MIN
HTTP_SUCCESS_LIMIT = plugin_catalog.HTTP_SUCCESS_LIMIT
HTTP_RATE_LIMIT_STATUS = plugin_catalog.HTTP_RATE_LIMIT_STATUS
PluginSpec = plugin_catalog.PluginSpec
Connection = plugin_catalog.Connection
PluginError = plugin_catalog.PluginError
PluginAccessError = plugin_catalog.PluginAccessError
_Credentials = plugin_catalog._Credentials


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
        return plugin_credentials.secret(value, required=required)

    @staticmethod
    def _supabase_endpoint(endpoint: str) -> str:
        return plugin_credentials.supabase_endpoint(endpoint)

    def _prepare(self, provider: str, token: str, endpoint: str, api_key: str) -> _Credentials:
        return plugin_credentials.prepare(self, provider, token, endpoint, api_key)

    def connect(
        self,
        provider: str,
        token: str,
        endpoint: str = "",
        api_key: str = "",
        cancel: Cancellation | None = None,
    ) -> Connection:
        return plugin_operations.connect(self, provider, token, endpoint, api_key, cancel)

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
        return plugin_operations.read(self, provider, cancel)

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
        return plugin_transport.request(
            self, provider, credentials, method, url, body=body, params=params, cancel=cancel
        )
