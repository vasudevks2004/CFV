# naadan.ai Android, widgets and Chat / Work delivery

## Delivered

- Signed universal Android APK: `dist/naadan-ai-android.apk` (681,478 bytes). Package `ai.naadan.mobile`, version 1.0.0, minimum API 26, target API 36. Exact SHA-256 and signing certificate fingerprint are recorded in `ANDROID-APK.json` and `dist/SHA256.txt`.
- Native phone UI with Chat / Work modes, saved conversation history, confirmed deletion, Stop, dark/light appearance, encrypted pairing and connection controls.
- Two actual AppWidgetProvider/RemoteViews widgets: Quick ask and Workspace. Both were placed in the emulator's launcher; New chat and Quick ask opened the app successfully. The workspace widget showed its cached status, model and explicit last-checked timestamp.
- Desktop pairing dialog under Settings → Phone & home-screen widgets, plus Chat / Work switching and confirmed chat deletion.
- Shared Work processing that makes a brief plan, drafts each step and saves `plan.json`, step files and `result.md` in a fresh allowlisted project folder. Progress follows completed operations. It does not claim external actions or execute generated code. Existing desktop project tools remain separate.
- Transactional deletion of conversation messages and their FTS index entries, including phone-job cache cleanup and guards against deletion during active work.
- Build and USB-install helpers. Phone installation and setup are documented in `mobile/README.md`; a copy is included at `dist/SETUP.md`.

## Verification

- **131 pytest tests passed**, including original desktop features, the phone API, Work processing, shared history, cancellation, deletion/search cleanup, request bounds and duplicate-send behavior.
- Ruff passed for app, tests and scripts. Mypy passed for all **31** application source files.
- Release APK and Android test APK built successfully with Gradle 9.3.1 / Android Gradle plugin 9.1.0. Gradle's official distribution checksum is pinned.
- APK signature verified with Android SDK `apksigner`. The local release signing password is protected with Windows DPAPI; signing material is ignored by Git.
- Android release lint: **0 errors, 34 warnings**. Warnings include deliberate pinned-certificate TrustManager usage, older-API fallback attributes, resource/localization suggestions and build-version notices. No blanket lint-error suppression was used.
- **20 device-side checks passed** on an Android API 36 emulator using the signed release APK. They exercised Android Keystore credential encryption, malformed/public/HTTP pairing rejection, a rejected wrong certificate pin, valid HTTPS, idempotent Work submission, plan/result generation, shared history, deletion, widget registration/resources and visible Chat/Work controls.
- Both widgets were then added through the launcher's real Add to home screen prompts. Their new-chat actions were exercised and the resulting app UI was checked.
- A real **qwen3.5:4b** model completed one short Chat response and one short Work task through the verified HTTPS phone API. The Work result was saved successfully. Raw results are in `MOBILE-INFERENCE.json`. These are tiny functional diagnostics on an online machine, not speed/quality benchmarks or offline certification.
- Native phone, desktop Chat/Work, pairing QR and widget screenshots were visually inspected. Screenshots are local under ignored `artifacts/screenshots/phone-*.png` and `desktop-chat-work.png`.

## Limits and runtime behavior

No physical phone was connected; the only Android device available was the review emulator. No app was silently installed on a physical handset. The APK is ready to transfer/install, and the USB helper can install it after a phone is connected and Android debugging is authorized. No iPhone package is included.

The laptop remains the AI host and must stay awake and reachable. Wi-Fi access is off at startup and requires enabling the chosen private IPv4 listener. Pairing tokens and certificate identities rotate when access is enabled again. Device credentials are protected by Android Keystore; backup/transfer rules exclude app data. Phone traffic is certificate-pinned HTTPS and never exposes desktop file tools, arbitrary models or plugin credentials.

Desktop and phone tasks share the desktop's Ollama object, state guard and GPU lease. Shutdown revokes access, cancels phone work and waits before closing the shared SQLite store. If an underlying operation cannot stop within its bounded wait, the desktop refuses to close the store and asks the user to try closing again after the response stops.

Work text files remain separate project artifacts after deleting their conversation. Chat deletion removes active database/search records; it does not promise deletion of independent backups or synced copies. Existing user conversations/settings were preserved during verification, which used isolated temporary profiles.
