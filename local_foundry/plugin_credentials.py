"""Credential syntax and fixed provider endpoint validation."""

from __future__ import annotations

import base64
import json
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from local_foundry.plugin_catalog import (
    FIRST_NON_PRINTABLE_ASCII_CODEPOINT,
    JWT_SEPARATOR_COUNT,
    LAST_ASCII_WHITESPACE_CODEPOINT,
    MAX_CREDENTIAL_CHARS,
    PluginError,
    _Credentials,
)

if TYPE_CHECKING:
    from local_foundry.plugins import PluginManager


def secret(value: str, *, required: bool) -> str:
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


def supabase_endpoint(endpoint: str) -> str:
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


def prepare(self: PluginManager, provider: str, token: str, endpoint: str, api_key: str) -> _Credentials:
    self._spec(provider)
    token = self._secret(token, required=provider != "supabase")
    if provider != "supabase":
        if endpoint or api_key:
            raise PluginError("This app uses its built-in endpoint; extra URLs and keys are not accepted.")
        return _Credentials(token)
    endpoint = self._supabase_endpoint(endpoint.strip())
    api_key = self._secret(api_key, required=True)
    if not re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]+", api_key):
        raise PluginError("Use a Supabase publishable key. Secret and service-role keys are not accepted.")
    if token.startswith("sb_secret_"):
        raise PluginError("Use a signed-in user token, not a Supabase secret key.")
    if token.count(".") == JWT_SEPARATOR_COUNT:
        try:
            payload = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        except (ValueError, UnicodeError):
            raise PluginError("Enter a valid signed-in user access token.") from None
        if not isinstance(claims, dict) or claims.get("role") != "authenticated":
            raise PluginError("Use an authenticated user token. Privileged database tokens are not accepted.")
    elif token:
        raise PluginError("Enter a signed-in user's JWT access token, or leave it blank.")
    return _Credentials(token, endpoint, api_key)
