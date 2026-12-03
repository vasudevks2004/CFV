# naadan.ai 1.3.1 UI polish

## Changes

- Desktop uses the sidebar as its everyday Chat/Work switch. Answer style is a compact composer action; model, approved-memory and project options sit behind **Options**. The composer starts small, grows with text and wrapping, and has a bounded height.
- A pending answer-style question appears once inside the conversation with draft-only choices and Copy. Switching chats preserves the question's state. Choices and follow-ups continue to protect an existing unsent draft.
- Desktop Work uses a compact progress/result strip. Completed details collapse while **Open result** stays available for the recorded saved artifact. Settings use a bounded reading width and clearer primary/secondary actions.
- Android has a smaller header and one Chat/Work control. Search, connection, deletion, appearance and outbox remain available through the menu. Answer preferences use compact rows with comfortable touch targets. Framing choices appear in one assistant card, and finished Work steps can expand without hiding the saved result.
- Android presents one combined connection/content state. A reachable laptop showing a cached conversation is described explicitly; Refresh reloads that conversation. Offline, checking, searching, unavailable AI and phone-saving problems have distinct states. Foreground reconnection and stale callbacks must not present old reachability as a new successful check.

## Preservation boundaries

This is a UI update. It retains existing chats, per-chat answer preferences and explicit new-chat defaults, draft-only follow-ups, copy content, approved-memory boundaries, Work artifacts and queued-message controls. Pairing authentication, exact certificate verification and existing signing identities remain in place. No automatic outbox send is introduced.

The local model and teaching policy are unchanged in this release. The instruction-following and explanation errors recorded in [the 1.3.0 report](USABILITY-RELEASE.md) still apply; a cleaner interface does not establish answer correctness.

## Layout evidence

Desktop capture files under `screenshots/`:

- `ui-polish-framing-dark.png` and `ui-polish-framing-compact.png`
- `ui-polish-settings-dark.png` and `ui-polish-settings-light.png`
- `ui-polish-style-editor-light.png`
- `ui-polish-work-result-dark.png`, `ui-polish-work-compact.png` and `ui-polish-composer-expanded.png`

Android stable captures reviewed in both themes: `ui-polish-android-light.png`, `ui-polish-android-dark.png`, `ui-polish-android-narrow-light.png`, `ui-polish-android-narrow-dark.png`, `ui-polish-android-preferences-light.png` and `ui-polish-android-preferences-dark.png`. Narrow views and preference editors target 320 dp. Captures were taken after transitions settled; the compact controls and dialog rows remained accessible.

## Verification and delivery

- **410 application tests passed** in 103.22 seconds. Ruff and mypy passed (46 source files). Four new UI contracts cover the single visible mode switch, one inline framing card across chat changes, expanding/wrapping composer and compact saved Work results.
- A stricter shutdown check exposed a queued draft restore after a fast Quit. The callback now returns when the window is closing. The final full run passed with that guard.
- **121 native Android checks passed**, with the final build also exercised at 320 dp. Process-death/offline recovery preserved the draft, cached response, saved preference and unsent outbox; no automatic queued send occurred. Android lint: 0 errors, 44 warnings.
- Explicit phone Refresh after reconnection loaded the laptop transcript, retained the unsent draft and changed the combined footer from live-link/saved-copy to Ready.
- A final read-only Android-to-installed-laptop HTTPS status check passed with exact certificate verification and no USB forwarding. No production test chats were created.
- The actual frozen executable passed its icon, trust-anchor, inline-diagram, preference, Work and compact-composer checks. Actual local inference over pinned HTTPS completed; isolated preferences/history survived a process restart, remained isolated between chats, and handled Skip and JSON-only arithmetic.
- Desktop **1.3.1** is installed at `C:\Users\vasud\AppData\Local\Programs\naadan.ai\releases\1.3.1-b682a07be166ea6b\naadan.ai.exe`. The existing Desktop/Start Menu shortcuts point there. Installed controls were inspected; hide to tray and shortcut reopening retained the same process, normal Quit ended it, and the shortcut opened a new process.
- A verified pre-update SQLite backup was created. Exact before/after comparisons, while the app was closed, confirmed conversations, messages, memories, drafts, recipes, settings, phone jobs, saved app connections, phone identity, both signing identities and existing backups were preserved.

The signed desktop ZIP is `dist/naadan-ai-desktop-1.3.1.zip`, 307,851,477 bytes; SHA-256 `21851eee6c64077815c52a3f5bffbe4115b7e97360284e54e16ff3bb415ef0be`. Its Ed25519 signature and all 5,353 payload files verified; this is not Windows Authenticode. Previous installed releases and ZIPs remain available.

The Android update is `dist/naadan-ai-android.apk`, **1.3.1 (6)**, 715,550 bytes; SHA-256 `238295c7b330e6e64c6d70d802d610619aa94240ec52b7fda2e169526dfab55c`. The existing certificate fingerprint remains `7dc8512132cf1f135c28568a45884f40edb0c73c240a89a0ed6ca8b27d8811ce`. The desktop package embeds this final APK.

Receipts: `DESKTOP-RELEASE.json`, `ANDROID-APK.json`, `UI-POLISH-INSTALLATION.json`, `ui-polish-preservation.json`, `frozen-ui-polish-delivery.json` and `ui-polish-validation.json`.

## Remaining limits

No physical-phone or physical-widget testing is claimed. An actual Windows reboot/login and extended daily use remain separate acceptance checks. This UI task makes no firewall changes: the previous scoped-rule refresh was canceled at the Windows permission prompt and remains incomplete. The final Android build reached the installed 1.3.1 laptop listener through its Wi-Fi address using pinned HTTPS with no USB forwarding. This read-only emulator check does not establish physical-phone Wi-Fi access.
