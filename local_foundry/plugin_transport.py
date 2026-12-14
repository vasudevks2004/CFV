"""Bounded, cancellation-aware transport for explicitly requested app data."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import httpx

from local_foundry.events import Cancellation, Cancelled
from local_foundry.plugin_catalog import (
    HTTP_RATE_LIMIT_STATUS,
    HTTP_SUCCESS_LIMIT,
    HTTP_SUCCESS_MIN,
    MAX_RESPONSE_BYTES,
    SPECS,
    PluginAccessError,
    PluginError,
    _Credentials,
)

if TYPE_CHECKING:
    from local_foundry.plugins import PluginManager


def _headers(provider: str, credentials: _Credentials) -> dict[str, str]:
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
    return headers


def _check_status(self: PluginManager, provider: str, response: httpx.Response) -> None:
    name = SPECS[provider].name
    if response.is_redirect:
        raise PluginError(f"{name} redirected the request. No credentials were forwarded.")
    status = response.status_code
    if HTTP_SUCCESS_MIN <= status < HTTP_SUCCESS_LIMIT:
        return
    if status in (401, 403):
        self.disconnect(provider)
        raise PluginAccessError(
            f"{name} refused access (HTTP {status}). Check your token and its read permissions."
        )
    if status == HTTP_RATE_LIMIT_STATUS:
        raise PluginError(f"{name} is rate limiting requests. Try again later.")
    raise PluginError(f"{name} request failed (HTTP {status}). Try again later.")


def _response_data(response: httpx.Response, name: str, cancel: Cancellation | None) -> dict | list:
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
    return data


def _provider_data(self: PluginManager, provider: str, data: dict | list) -> None:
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
            raise PluginAccessError("Slack credentials are no longer valid. Connect the workspace again.")
        raise PluginError(
            "Slack needs channels:read permission."
            if missing_scope
            else "Slack refused the request. Check the token and workspace access."
        )
    if provider == "linear" and isinstance(data, dict) and data.get("errors"):
        raise PluginError(
            "Linear could not complete the read query. Check the API key's read and team permissions."
        )


def _stream(
    self: PluginManager,
    client: httpx.Client,
    provider: str,
    method: str,
    url: str,
    headers: dict[str, str],
    body: dict | None,
    params: dict | None,
    cancel: Cancellation | None,
) -> dict | list:
    with client.stream(method, url, headers=headers, json=body, params=params) as response:
        if cancel:
            cancel.check()
        _check_status(self, provider, response)
        data = _response_data(response, SPECS[provider].name, cancel)
        _provider_data(self, provider, data)
        if cancel:
            cancel.check()
        return data


def request(
    self: PluginManager,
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
    headers = _headers(provider, credentials)
    name = SPECS[provider].name
    self.indicator(f"ONLINE · {name} · requested app data")
    try:
        with httpx.Client(
            trust_env=False, follow_redirects=False, timeout=20, transport=self._transport
        ) as client:
            if cancel:
                cancel.add(client.close)
            try:
                return _stream(self, client, provider, method, url, headers, body, params, cancel)
            finally:
                if cancel:
                    cancel.remove(client.close)
    except Cancelled:
        raise
    except (httpx.HTTPError, OSError, RuntimeError, ValueError):
        if cancel:
            cancel.check()
        raise PluginError(f"Could not reach {name}. Check your internet connection and try again.") from None
    finally:
        self.indicator("OFFLINE · local processing")
