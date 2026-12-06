# naadan.ai 1.4.0 Sites update

## What changed

Sites is a local website builder in the existing app. The laptop sidebar and phone menu open saved projects, creation requests, revisions, previews, version history, check results, ZIP export and reversible version restore. Chat and Work retain their separate drafts and behavior.

The builder produces exactly `index.html`, `style.css` and `app.js`. A version becomes current only after the actual local file, JavaScript, HTML, CSS and browser checks pass, including desktop and phone widths. Failed or stopped attempts retain their request and draft files while the last checked version remains available. Public hosting, domains, accounts, databases and payment processing are separate capabilities; this feature does not publish a website.

Accepted requests have durable, private payloads and idempotency receipts. Restarting or reconnecting cannot silently create duplicate projects. Pending storage writes remain visible, reserve the task slot and prevent unsafe quitting. A late Stop cannot undo a checked version already saved. Revisions plan against the existing files so their checks refer to the page's real controls.

The desktop shows actual build events and separate Checks, Versions and Activity views. Its screenshots are captured at the stated width. The phone has comfortable controls, encrypted drafts and request recovery, explicit safe retry and storage warnings. Later unsent edits remain intact when a build fails or a previous version is restored.

## Boundaries and reliability

Sites uses the existing paired HTTPS service, certificate verification, bearer authentication, strict Host rules and browser-Origin rejection. It exposes fixed UUID routes and bounded data rather than arbitrary paths. Preview/export reads validate file sizes, hashes and local policy. Only the three public website files are served or exported; private request journals and credentials remain outside those results.

Generated code has no privileged assistant bridge. The desktop preview opens a separate local website origin with restricted resources. The phone preview disables JavaScript, external loads, file/content access and browser permissions; its label explains that interactive checks happen on the laptop. JavaScript remains in exported source. Existing diagram rendering remains inert.

Installed browser/image workers now run the explicitly selected console Python directly under the existing supervised process tree. This fixes the demonstrated windowed-launcher defect that lost browser results. The two-module allowlist and fixed trusted import path prevent generated project files from shadowing workers. Cancellation was tested against both a worker and its child process. Optional Node.js and Python/browser dependencies remain separate from the desktop package; missing tools produce actionable retained-draft failures.

## Validation

- **512 Python application tests passed** in the final full run. Ruff and mypy passed; mypy checked 49 source files. The suite covers existing chats, preferences, Work, drafts, history/deletion, authenticated connections and updates as well as Sites persistence, isolation, bounds, retries, cancellation, corruption and storage failures.
- Native Android **121 existing checks and 90 Sites checks passed**. Sites checks passed at both 411 dp and 320 dp; the final regression run used 320 dp. Release/test builds and lint passed with 0 errors and 48 warnings.
- Actual desktop Sites layouts were inspected in both themes at 1360 and 840 logical pixels. Actual Android project layouts were inspected in both themes at 320 dp. Screenshots are under `artifacts/screenshots/sites-*`.
- Existing signing identities were reused. Both installation preservation comparisons passed for conversations, messages, memories, drafts, recipes, settings, phone jobs, saved projects, saved connections, phone identity, signing material and existing backups. Verified SQLite backups were created before switching packages. No test chats were sent to the production profile.
- Shortcut opening, close to tray, reopening the same process and normal Quit were observed before desktop control was stopped. The final installation is also checked independently through its frozen self-check and an isolated profile. Its current-profile activation state is recorded in `SITES-INSTALLATION.json`.

## Real local-model evaluation

Model quality is separate from application test results. The actual downloaded `qwen3.5:4b` planner and `qwen2.5-coder:7b` coder were used at context 4096. A bakery page with a working reveal button passed real desktop and 390-pixel browser checks. Its generated source and the before/after evaluation are retained separately.

The initial model trial failed strict null checks and planned a hidden element check without clicking its trigger. Explicit ordered-check and guarded-code guidance corrected that controlled example without relaxing validation. A real revision then exposed missing planning context: invented selectors did not match the existing page. Providing existing source to the planning step corrected the repeat trial, which changed the requested hours to 8 AM–6 PM, retained the button behavior and passed all eight check groups on its first attempt.

The first installed trial also found the application launcher defect described above; that failure is retained separately from model-quality evidence. Final installed creation, revision, restore, export and restart results are recorded in `frozen-sites-delivery.json`. Passing these examples does not guarantee arbitrary generated sites or answers are correct.

## Remaining limits

Public hosting is not connected. Physical-phone installation, physical-phone Wi-Fi, physical widgets and Android document-picker writes were not tested. The ZIP source, digest, prepared export bytes and native preview were tested on an Android emulator. Its cold-start SystemUI interruption was handled before the successful native runs.

No firewall repair was attempted in this task. The earlier scoped Windows rule refresh remains incomplete after its canceled OS permission prompt; existing security policy was preserved. Actual Windows reboot/login, extended daily use and a full image-model generation run are separate acceptance checks.

Receipts include `sites-validation.json`, `sites-android-validation.json`, `sites-preservation.json`, the corrected/final preservation reports, `sites-model-evaluation*.json`, `sites-model-source*.json`, `sites-revision-context-evaluation.json`, `frozen-sites-delivery*.json`, `DESKTOP-RELEASE.json` and `ANDROID-APK.json`. The local contract and rerunnable HTTP checks are documented in `docs/SITES-API.md`.

## Delivered builds

Desktop **1.4.0** is installed at `C:\Users\vasud\AppData\Local\Programs\naadan.ai\releases\1.4.0-bcfd8e8c9f34cf51\naadan.ai.exe`. Both existing shortcuts target this verified payload. The signed ZIP is `naadan-ai-desktop-1.4.0.zip` (307,942,540 bytes), SHA-256 `a1f717ec3276008ec5935fa21c67ec7b8aae39206bd12ded45b90f94054ed2d7`. All 5,353 files and the Ed25519 signature verified; this local release signature is not Windows Authenticode. The stable rollback target remains 1.3.1.

Android **1.4.0 (7)** is `dist/naadan-ai-android.apk` (734,570 bytes), SHA-256 `e45ef8ad092f4d8dd344bc6cc0c91c7e7a9d3a543a12e811e422c5961f5f9299`. The existing certificate fingerprint is `7dc8512132cf1f135c28568a45884f40edb0c73c240a89a0ed6ca8b27d8811ce`. The desktop package embeds this same APK.

The final installed trial passed creation, revision, restoration, ZIP integrity, both browser widths, restart persistence and duplicate prevention. The requested 8 AM and 6 PM text was independently found in the saved revision source; browser interaction checks passed separately.

**Current-profile activation still needs the user:** desktop control was stopped, so the existing app was left open. Use **Settings → Quit naadan.ai**, then open the desktop shortcut. Closing its window alone may keep it in the tray. The final payload has already passed independent installed testing.
