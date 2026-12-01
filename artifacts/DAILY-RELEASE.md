# naadan.ai 1.2 — daily reliability and teaching

## Installed desktop and phone update

The Windows desktop release was verified and installed under the current user's
local Programs folder. The existing **naadan.ai** Desktop and Start Menu shortcuts
now target the installed executable. The application bundles Python and Qt;
Chat/Work no longer depend on launching the source checkout's virtual environment.
The final public package metadata is in `DESKTOP-RELEASE.json`.

The release ZIP is verified with the builder's pinned Ed25519 public key before
activation. Previous verified installations are retained, and Settings exposes
verified update/rollback controls. This local signature is **not Windows
Authenticode** and does not imply a Microsoft/CA publisher badge. Ollama/model
weights and optional CUDA-image, browser and Node validation runtimes remain
separate. Existing optional runtime and model locations were retained on this
laptop. New provider OAuth registrations were not created; existing read-only
token connectors support optional Windows-account-protected saved connections.

The Android update is **1.2.0, version code 3**, package `ai.naadan.mobile`.
It uses the existing signing certificate and installs as an update without
uninstalling the app. Its final SHA-256 is
`384eb986bfc09592eea959ddec80b480439b6c8d411a28df6016b927e61fa43e`;
size is **701,766 bytes**. See `ANDROID-APK.json`.

## Recovery and data protection

- Closing the desktop window can retain the background tray host and phone
  service. Explicit Quit/Pause controls and optional Windows-login launch remain
  user choices. A single local owner prevents duplicate profile writers.
- Unsent desktop drafts are saved per conversation. Prompt acceptance and its
  response placeholder commit together before clearing the composer. Responses
  checkpoint while streaming. Failed disk writes retain visible work and expose
  recovery/copy controls rather than a false saved state.
- Phone accepted requests, UUID deduplication, partial responses and task states
  survive a server restart. Interrupted tasks are marked honestly; the app does
  not silently replay work or claim exact model-state resumption. Deleted-request
  tombstones prevent an old accepted retry from resurrecting a deleted chat.
- Chats/settings use versioned SQLite migrations, consistent daily/manual
  backups, export and restore with a pre-restore safety copy. Corrupt active
  profiles can recover from a compatible backup through an explicit chooser;
  original DB/WAL/SHM files are retained and interrupted swaps are resumable.
- Active data is now in `C:\Users\vasud\AppData\Local\naadan.ai`. The original
  source-folder database and protected identity were retained after migration.
  Chat/settings backups do not include model weights or external Work files.
- Android saves encrypted atomic drafts, cached conversations and an explicit
  Outbox. Reopening does not automatically send an old queued prompt. Widget
  status includes its last check and is not continuous monitoring.
- The shell can open saved history/settings when Ollama is unavailable. Local
  engine checks/recovery use bounded retry delays. Stale results from an old
  endpoint cannot overwrite current connection state.

## Trusted reconnection

Pairing retains its certificate pin and token when the laptop's private address
changes. Foreground Android discovery is bounded to the current Wi-Fi subnet and
the saved port; it must verify the exact TLS pin before transmitting the token
or saving an updated URL. No UDP listener or public internet endpoint was added.

The final installed release is **1.2.0-6e8cde06ad23d9d1**. A native Android
emulator reached its pinned HTTPS listener directly over the laptop's current
Wi-Fi address, **172.17.19.147**, with all ADB reverse mappings removed.

The scoped firewall repair succeeded using Windows' built-in PowerShell after
the earlier canceled elevation flow. Subsequent read-only inspection returned
`ok=true`, `blocked=false`, `allow_rule_valid=true`, `repair_needed=false` on
**Wi-Fi**, remote subnet **172.17.19.0/24**, Public profile, TCP **8765**. The
rule targets the exact final executable, Wi-Fi interface, remote subnet and TCP
port; Windows Firewall stays enabled. The repair backup is
`C:\Users\vasud\AppData\Local\naadan.ai\phone-network\2bd4f29f-118f-445d-862a-fa20fc8d06b6.json`.
The installed app also passed an authenticated, certificate-pinned HTTPS status
check reporting both the local runtime and model ready. No physical phone was
attached, so physical-device access remains untested. A different network/subnet
may require another scoped repair through **Connect phone → Fix connection**.

## Teaching approach

The user's shared Django review is the format reference. Both laptop and phone
Chat use the same default **Step by step** policy, with **Short answers** and
**Detailed lessons** selectable in Settings. It encourages simple definitions,
concrete examples, comparison tables, explained code, practical steps, expected
results, review answers and practice. Follow-up buttons prepare drafts and never
silently send them. The phone renders native headings, scrolling tables and code
with exact-source copy actions.

`teaching-model-smoke.json` records three real local-model structural checks.
These passed, but manual review still found limitations in the small model's
technical accuracy and instruction precision. This is a teaching-style
improvement, not proof of ChatGPT-level reasoning or error-free factual answers.

## Completed validation and remaining field work

- Full Python suite after the final installer correction: **268 passed**.
  Ruff passed and mypy reported no issues in **41 source files**.
- Native Android final update: **48 passed**, including TLS, protected storage,
  Work, history/deletion, widgets, native lesson headings/tables and exact code/
  message copying. A separate real force-stop/offline scenario preserved the
  draft, cached response and unsent Outbox without automatic delivery.
- Android release build/lint/signature verification passed: **0 lint errors,
  44 warnings**. Warnings are not represented as a warning-free build.
- Final frozen desktop runtime self-check passed with Qt **6.12.0**, its icon,
  required resources and trusted release key. The complete frozen application
  also started with a disposable profile and served authenticated pinned HTTPS.
- A native Android emulator reached the actual installed desktop application
  directly over its Wi-Fi address using pinned HTTPS, with **all ADB reverse
  mappings removed**. This was a read-only status request; no user conversations
  were created or deleted.
- Native Qt visual checks covered dark/light chat, welcome, compact layout and
  Work. Real local-model daily smoke checks passed three small cases; they are
  not a broad quality benchmark or Wi-Fi-off hardware certification.

No physical phone was attached. Physical-device sleep/wake, Windows reboot and
seven days of ordinary use are **not certified by these tests**. The explicit
checklist in `docs/DAILY-RELIABILITY.md` remains available for that field work.
