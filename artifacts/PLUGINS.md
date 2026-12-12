# naadan.ai Plugins delivery

Added a Plugins sidebar page with GitHub, Notion, Slack, Linear, Todoist and Supabase connectors. The catalog includes account verification, session status, connection instructions, supported data loading, disconnect and explicit Add to chat. Draft text is preserved and no chat message is sent automatically.

The existing desktop shortcut loads this checkout. Close and reopen naadan.ai, then choose Plugins. Real accounts remain disconnected until the user enters their provider credentials and clicks Connect & verify. Tokens are session-only and are not stored in SQLite. Supported operations and setup are documented in `docs/PLUGINS.md`.

## Checks

- Complete suite: **100 passed** (`python -m pytest -q`, 25.76 seconds).
- Ruff: passed for app, tests, scripts and `postman/run_plugins.py`.
- Mypy: passed for all 28 app source files.
- Native previews: inspected dark/light Plugins layouts and compact 1000 × 700 GitHub/Supabase forms in a temporary profile. Supabase's longer form scrolls.
- UI flow: connection verification, loading, draft attachment, disconnect, rejected credentials and global Stop were exercised with fixture responses.
- Provider contracts and boundaries: 50 backend tests cover six providers, auth failure/revocation, cancellation, response limits, redirects, safe errors, credential redaction and connection races.
- Local Postman simulation: **13 checks / 19 HTTP requests**, across all six providers and representative failures. See `PLUGIN-SIMULATION.md` and `.json` for evidence and limits.
- Fixed a telemetry shutdown race found while closing test windows; a delayed sample no longer emits after the UI closes.

No live account credentials were available or used. These checks establish implementation behavior against local provider fixtures, not successful login to the user's accounts. No new hardware or offline-inference certification is claimed.

Preview images are local files under `artifacts/screenshots/plugins-*.png` and are ignored by Git. User conversations and settings were preserved; screenshots used a temporary profile.
