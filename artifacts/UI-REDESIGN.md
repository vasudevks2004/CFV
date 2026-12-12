# naadan.ai interface update

The requested Claude/Codex blend is implemented in the existing desktop app. It uses a compact sidebar, integrated conversation history/search, a spacious chat canvas, warm typography, neutral dark/light palettes and a unified composer. The circuit-N desktop identity is retained.

The pet widget, animation source, sprite and generator have been removed. A header status label is driven by actual task state events. Stop, model selection, approved memory, workspace tools and the other six app screens remain available.

## Validation

- `python -m pytest tests/test_ui.py -q`: 11 passed. Covers streaming/history, Stop cancellation, scheduled recipes, memory controls, all six pages/themes, welcome suggestions and sidebar conversation reopening/search.
- `python -m ruff check local_foundry tests scripts`: passed.
- `python -m mypy local_foundry`: passed, 26 source files.
- `git diff --check`: passed.
- Native Qt previews inspected in dark and light modes, with an empty chat, a saved sample conversation and Workspace. A 1000 × 700 compact layout was also checked. The sample conversation is UI review data in a temporary profile, not an inference benchmark.
- Peer review exercised Return on history, Ctrl+K search, Ctrl+N new chat and long-message scrolling. Fixed live/reopened user-message styling and the active-history-row highlight.

Preview images are under `artifacts/screenshots/redesign-*.png` (local, ignored by Git). Existing user conversations and settings were preserved; visual review used a separate temporary profile.

## Desktop

The existing `naadan.ai.lnk` desktop shortcut points to this checkout and needs no reinstall. Close and reopen the app to load the updated Python UI. An already-running instance keeps the old interface until reopened.

This is an interface validation. It does not change the hardware/offline certification status documented in `VERIFICATION.md`.
