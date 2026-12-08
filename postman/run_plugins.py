"""Run the real PluginManager against the local Postman simulation only.

The optional httpx transport seam rewrites known provider requests to loopback
AFTER production endpoint selection/credential validation. It never forwards
unknown hosts and does not relax production URL rules.
"""

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.events import Cancellation, Cancelled
from local_foundry.plugins import PluginError, PluginManager

HOSTS = {
    "api.github.com": "github",
    "api.notion.com": "notion",
    "slack.com": "slack",
    "api.linear.app": "linear",
    "api.todoist.com": "todoist",
    "fixtureproject.supabase.co": "supabase",
}


class LocalSimulationTransport(httpx.BaseTransport):
    def __init__(self, port=4516):
        self.port = port
        self.case = "success"
        self.requests = []

    def handle_request(self, request):
        provider = HOSTS[request.url.host]
        self.requests.append((provider, request.method, request.url.path, self.case))
        local = request.url.copy_with(
            scheme="http", host="127.0.0.1", port=self.port, path=f"/{provider}{request.url.path}"
        )
        headers = dict(request.headers)
        headers["host"] = "127.0.0.1"
        headers["x-fixture-case"] = self.case
        with httpx.HTTPTransport() as network:
            response = network.handle_request(
                httpx.Request(request.method, local, headers=headers, content=request.read())
            )
            raw = response.read()
            return httpx.Response(
                response.status_code, headers=response.headers, content=raw, request=request
            )

    def close(self):
        pass


transport = LocalSimulationTransport()
indicator = []
manager = PluginManager(indicator.append, transport=transport)
checks = []
for provider in HOSTS.values():
    extra = (
        {"endpoint": "https://fixtureproject.supabase.co/rest/v1/items", "api_key": "sb_publishable_fixture"}
        if provider == "supabase"
        else {}
    )
    token = "" if provider == "supabase" else "fixture-not-a-real-credential"
    connection = manager.connect(provider, token, **extra)
    assert connection.provider == provider and connection.account
    result = manager.read(provider)
    assert isinstance(result, (dict, list))
    assert manager.connection(provider) is not None
    manager.disconnect(provider)
    assert manager.connection(provider) is None
    checks.append({"provider": provider, "case": "connect-read-disconnect", "outcome": "passed"})

for scenario, expected in [
    ("unauthorized", "HTTP 401"),
    ("rate-limit", "rate limiting"),
    ("redirect", "redirected"),
    ("oversize", "2 MB"),
    ("html-error", "HTTP 502"),
]:
    transport.case = scenario
    before = len(transport.requests)
    try:
        manager.connect("github", "fixture-not-a-real-credential")
    except PluginError as error:
        assert expected in str(error), str(error)
        assert "fixture-not-a-real-credential" not in str(error)
        assert manager.connection("github") is None
        assert len(transport.requests) == before + 1
        checks.append({"provider": "github", "case": scenario, "outcome": "passed", "message": str(error)})
    else:
        raise AssertionError(scenario + " should fail")

transport.case = "success"
manager.connect("github", "fixture-not-a-real-credential")
transport.case = "unauthorized"
try:
    manager.read("github")
except PluginError:
    assert manager.connection("github") is None
    checks.append({"provider": "github", "case": "revoked-token-read-disconnect", "outcome": "passed"})
else:
    raise AssertionError("revoked read should fail")

cancel = Cancellation()
cancel.stop()
before = len(transport.requests)
try:
    manager.connect("github", "fixture-not-a-real-credential", cancel=cancel)
except Cancelled:
    assert len(transport.requests) == before
    checks.append({"provider": "github", "case": "canceled-before-request", "outcome": "passed"})
else:
    raise AssertionError("canceled operation should fail")
assert indicator[-1] == "OFFLINE · local processing"
manager.close()
report = {
    "environment": "local Postman 1.95.0 simulation, no real app credentials",
    "checks": checks,
    "requests": transport.requests,
    "request_count": len(transport.requests),
}
Path(".runtime/plugins-simulation-result.json").write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
