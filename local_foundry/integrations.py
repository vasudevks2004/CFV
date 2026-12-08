"""Optional read-only providers; no startup calls, redirects, background polling or saved secrets."""

import json
import re
from collections.abc import Callable
from typing import cast
from urllib.parse import urlsplit

import httpx

from local_foundry.events import Cancellation
from local_foundry.security import Approvals, PolicyError


class Integrations:
    def __init__(self, approvals: Approvals, indicator: Callable[[str], None]) -> None:
        self.approvals, self.indicator = approvals, indicator
        self.enabled = {"github": False, "supabase": False}

    def request(
        self,
        provider: str,
        url: str,
        token: str,
        *,
        api_key: str = "",
        bearer: str = "",
        cancel: Cancellation | None = None,
    ) -> dict | list:
        if not self.enabled.get(provider, False):
            raise PolicyError("Integration is off")
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443):
            raise PolicyError("Only HTTPS provider endpoints are allowed")
        if provider == "github":
            valid = parts.hostname == "api.github.com" and parts.path.startswith("/repos/")
        else:
            valid = bool(
                re.fullmatch(r"[a-z0-9-]+\.supabase\.co", parts.hostname or "")
            ) and parts.path.startswith("/rest/v1/")
            if not api_key.startswith("sb_publishable_"):
                raise PolicyError("Use a Supabase publishable key; secret/service-role keys are forbidden")
        if not valid:
            raise PolicyError("Endpoint is outside the supported provider API")
        self.approvals.consume(token, "network", {"provider": provider, "url": url})
        self.indicator(f"ONLINE · {provider} · GET {url}")
        headers = {"Accept": "application/json"}
        if api_key:
            headers["apikey"] = api_key
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        try:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=20) as client:
                if cancel:
                    cancel.add(client.close)
                try:
                    with client.stream("GET", url, headers=headers) as response:
                        response.raise_for_status()
                        if response.is_redirect:
                            raise PolicyError("Redirect refused; confirm the target explicitly")
                        data = bytearray()
                        for chunk in response.iter_bytes():
                            if cancel:
                                cancel.check()
                            data.extend(chunk)
                            if len(data) > 2**21:
                                raise PolicyError("Provider response exceeds the 2 MB limit")
                        return cast(dict | list, json.loads(data))
                finally:
                    if cancel:
                        cancel.remove(client.close)
        finally:
            self.indicator("OFFLINE · local processing")
