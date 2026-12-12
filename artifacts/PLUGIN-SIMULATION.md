# Local app connector HTTP verification

On 2026-11-29, the real `PluginManager` passed **13 checks with 19 HTTP requests** against six local Postman simulation members. No real app credentials, accounts or provider writes were used.

- GitHub, Notion, Slack, Linear, Todoist and Supabase: connect, read the supported data view, then disconnect.
- GitHub fixture: safe handling of HTTP 401, HTTP 429, a refused HTTP 302 redirect, a JSON response exceeding 2 MiB, and an HTML HTTP 502.
- A successful connection followed by HTTP 401 on read cleared the connection.
- A cancellation set before connect made no HTTP request.

The Postman NDJSON log was inspected: every member was called, each failure case made one request, and the redirect target was never requested. The structured result is in `PLUGIN-SIMULATION.json`. Raw request logs remain ignored under `.runtime/`.

## Rerun

Postman CLI **1.95.0** was installed from the official `postman-cli` npm package inside the ignored workspace runtime. The CLI is signed out; published-owner mock discovery was skipped. The six checked-in mocks use the official API references listed in `postman/simulations/plugins/plugins.context.yaml` and answer 501 for unmodeled paths. Nothing was uploaded or deployed.

From the repository root, start the local server in one terminal:

```powershell
node .runtime/postman-cli/node_modules/postman-cli/bin/postman.js simulation run postman/simulations/plugins/plugins.sim.yaml --port 4516 --output ndjson --no-history
```

Then run the caller in another terminal:

```powershell
.venv\Scripts\python.exe postman/run_plugins.py
```

The fixture transport rewrites known provider requests to loopback only after production endpoint selection and credential validation. Production URLs and proxy settings are unchanged. The adapter performs actual socket HTTP through `httpx.HTTPTransport`; it never forwards unknown hosts. Fixture tokens are deliberately fake.

## Limits

This demonstrates the caller's behavior against these local stand-ins. Live permissions, account setup, provider pagination and changing API behavior still require verification with the user's own token in Plugins. The adapter buffers a local fixture response before returning it to the caller, so the oversized-response case proves rejection rather than production peak-memory behavior. Mid-request cancellation is outside this simulation run.

The task-owned simulation process tree was stopped after verification. The temporary global npm installation left by an interrupted first install was removed; the workspace-local CLI remains available for reruns.
