# naadan.ai desktop handoff

The desktop app is now named **naadan.ai**, with an original mint/cyan circuit-N logo.

- Desktop shortcut: `C:\Users\vasud\OneDrive\Desktop\naadan.ai.lnk`.
- Windowless entry point: `.venv\Scripts\pythonw.exe -m local_foundry.desktop`.
- Windows application identity: `naadan.ai.Desktop`, set on the shortcut and application process.
- Custom native icon: `local_foundry/assets/brand/naadan.ico`, containing 16/20/24/32/40/48/64/128/256 px images.
- Editable vector masters, transparent PNG exports and size proofs: `local_foundry/assets/brand/`.
- The old project-owned Local Foundry shortcut was migrated. The application data paths remain compatible with the existing installation.

## Actual launch verification

The corrected desktop shortcut was launched. Windows reported a visible naadan.ai application window with a nonzero native icon handle. The shortcut target, arguments, icon and AppUserModelID were read back from Windows; the actual values are recorded in `artifacts/naadan-desktop.json`. The app was left open for use.

The first windowless attempt stalled in a nested PowerShell startup check. That dependency was removed. The windowless launcher now checks the validated loopback Ollama endpoint directly, disables proxies and redirects, checks any existing version pin, and can start Ollama hidden when needed. Startup failures go to `data/naadan-desktop.log` and a native error dialog. The direct service check passed against Ollama 0.32.14.

## Checks

- Nine existing native UI tests passed after the branding update.
- Ruff passed; mypy passed for 27 application source files.
- SVGs rendered and PNG alpha corners were verified as transparent.
- All nine embedded Windows ICO dimensions were read back and verified.
- The logo was visually inspected at desktop sizes on light and dark backgrounds, and in the actual app layout.
- Launcher success/failure handling, hidden service startup, version checks and shortcut migration/identity/idempotence were checked during implementation.

This branding/desktop-launch change does not add a new hardware or offline certification. The previous runtime measurements and limits remain in `artifacts/VERIFICATION.md`.
