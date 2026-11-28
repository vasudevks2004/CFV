# Requirement mapping

This table maps the requested behavior to source and evidence. A feature implementation does not imply every hardware profile is certified.

| Requirement | Implementation | Evidence / limit |
| --- | --- | --- |
| Phase 0 benchmark, 20 tool + 10 coding cases, context, metrics, pin | `local_foundry/benchmark.py`, `telemetry.py` | Diagnostic JSON/CSV; offline gate refused active Wi-Fi; no pin created |
| Streaming chat, model selector, SQLite, GPU/RAM, unload, Stop | `app.py`, `ollama.py`, `storage.py` | Native Qt tests; real Qwen diagnostic and Stop report |
| Structured tools, schema validation, two retries | `agent.py`, `tools.py`, `ollama.py` | Unit tests and actual model write/readback report |
| Allowlisted files, destructive confirmations, untrusted results | `security.py`, `tools.py`, `app.py` | Policy, capability, provenance and UI tests |
| Controlled subprocesses and whole-tree Stop | `processes.py` | Real Windows parent/child termination and timeout tests |
| Portfolio spec, code, Git, preview, browser and four repairs | `workflow.py`, `webcheck.py`, `browser_worker.py` | Actual Qwen/Coder portfolio passed after one repair; fixture tests verify limits and no failed commit |
| Lint, types and browser checks | `web-tools/`, `lint_commands`, `scripts/check.py` | Raw phase-by-phase command output in `artifacts/checks.txt` |
| Events, workspace, diff, logs and local pet | `events.py`, `app.py`, `pet.py`, sprite asset | Qt state and Stop tests; actual task event report; original placeholder art |
| Image model lease, CUDA Diffusers, release after request | `images.py`, `image_worker.py` | CUDA tensor test and image diagnostic; experimental upgrades require separate measured validation |
| Visible, approvable and editable memory | `storage.py`, Memory screen | Real add/view/delete plus UI add/edit/approve/decline/delete tests |
| GitHub/Supabase off by default and confirmed network calls | `integrations.py`, Settings screen | Provider/host/capability tests with mocked transport; no user credentials supplied for live provider reads |
| Scheduler and saved multi-step recipes | `automation.py`, Recipes screen | Persistence, invalid-action rejection, actual scheduler-to-Qt ordered execution test |
| Windows launcher and shortcut | `launch.bat`, `scripts/launch.ps1`, `create-shortcut.ps1` | Actual launcher check and created desktop shortcut |
| Offline diagrams, charts, math, three repairs, exports | `diagrams.py`, bundled renderer assets | Real Chromium render/error tests and embedded Qt render test; Mermaid vector SVG, other formats raster SVG wrapper |
| Tokens, dark/light, accent, fonts, consistent icons | `assets/theme.json`, `theme.py`, vendor assets | Theme tests, native screenshot; Inter/JetBrains Mono OFL notices and Lucide ISC notice bundled |
| Read-only Windows UI tree | `windows_ui.py`, `ui_tree` registry entry | Outside-allowlist rejection tested; successful traversal of a user project executable remains unverified |
| README, changelog, rollback | `README.md`, `CHANGELOG.md`, local Git | Repository commits and workflow passing-state commit |

The app's project allowlist is its `projects/` folder. The selected project must be a new empty subfolder for portfolio generation. Core data is held in the checkout's `data/`; if the checkout is synced by OneDrive, operating-system synchronization is outside the app's control. Schedules require the app to remain open. Cloud model fallback is optional and is not implemented.
