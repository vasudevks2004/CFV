# Phase 4 Android quality results

Validated locally on Windows on 11 December 2026. Work remains local on
`codex/phase4-android-quality`; no push, publication or production installation
was performed.

## Delivered changes

- Reduced `MainActivity` from 1,317 lines to a 73-line lifecycle shell. Focused
  screen, transport, cache and presentation classes share one per-activity
  session and a small state holder.
- Centralized production `SharedPreferences` access while retaining storage
  namespaces, keys, encrypted records and durable-write ordering.
- Moved visible Android labels and typed client errors into resources. Added XML
  shell/composer/shared controls, consistent styles, day/night colors, readable
  spinner labels and large-font layouts with 48dp interactive targets.
- Extracted the existing pinned trust decision for direct tests. Preserved leaf
  fingerprint and validity verification, private-address/path restrictions,
  redirect rejection and existing request limits.
- Kept a pending Sites request available after authentication failure, with a
  regression check for recovery and stable request identity.
- Enabled R8 and resource shrinking with narrow compatibility keep rules.
  Retained existing signing configuration and added an explicit unsigned
  validation switch. CI verifies the wrapper before execution and includes an
  isolated emulator job with day and large-font night runs.

## Executed checks

| Check | Actual local result |
| --- | --- |
| Android JVM tests | 61 passed; 0 failures, errors or skips |
| Android lint, debug and release | 0 issues in both reports; warnings remain errors |
| Android isolated day emulator | 1 instrumentation test, 368 assertions passed |
| Android isolated night emulator, font scale 2.0 | 1 instrumentation test, 368 assertions passed |
| Debug application and test APK assembly | Passed |
| Unsigned release assembly, R8 and resource shrinking | Passed |
| Complete Windows regression | 934 passed, 1 skipped |
| Windows Python coverage | 86.42%; existing floor 86.30% retained |
| Ruff lint and formatting | Passed; 273 Python files formatted as required |
| Mypy | Passed; 165 source files checked |
| Python architecture/exception gate | Passed |
| Repository hooks | All 6 passed, including YAML and offline secret scanning |
| Workflow validation and Git whitespace check | Passed |

The 61 JVM tests include all 30 previous tests and 31 additions covering storage
semantics, URL/pairing boundaries, public X.509 trust fixtures and localized
errors. The existing richer release-review instrumentation retains its
assertions; four status calls now pass context and four composer lookups use
the stable XML view ID instead of a removed accessibility label.

The Windows skip is the existing symlink fixture: this account lacks permission
to create the required Windows symlink. No Python production code changed in
this phase. Existing Java compiler deprecation notes remain; the successful
Gradle command used `--warning-mode=fail`.

The local emulator was API 36 x86_64, named `naadan_phase4_quality`, using only
the `.quality` application and separate test data. The runner checks its
isolated package before storage writes. Local execution used an explicitly
verified emulator serial; no physical device was selected. Layout checks include
320dp views, wrapped labels, touch targets, diagrams, cached Work output and
draft-preserving follow-up actions. These are automated checks, not a complete
manual usability or screen-reader audit.
The final test APK was installed on that isolated emulator and both runs were
repeated after the retained release-review fixture's view lookup was corrected.
The owned emulator was then shut down.

The optimized release APK is unsigned and retains package/version
`ai.naadan.mobile`, `7` / `1.4.0`, minimum API 26 and target API 36. It contains
the same two network permissions, no test certificate assets and no private key
files. ZIP integrity, wrapper SHA-256 and optimization mapping outputs were
checked. Build details and SDK rationale are in [Android quality](ANDROID-QUALITY.md).

Local evidence is retained under ignored `.runtime/`: `phase4-final-build.log`,
`phase4-instrumented-day.log`, `phase4-instrumented-night.log`,
`phase4-windows-gates.log` and `phase4-release-apk-inspection.json`. Gradle XML,
lint and mapping reports remain under ignored `mobile/android/app/build/`.

## Remaining verification

- Hosted GitHub CI and its Linux/JDK 21 emulator environment have not run because
  this work has not been pushed. Local Android checks used JDK 24 with the
  existing Gradle cache; CI is configured for JDK 21.
- No physical-phone test, real laptop/phone TLS handshake, laptop-backed
  release-review instrumentation or signed production update was exercised.
- R8 output was built and inspected; its optimized production runtime has not
  been installed or exercised. The tested UI was the isolated debug variant.
- Target API 36 is intentional. API 37 targeting needs a separate Android local
  network permission/denial migration before it can preserve pairing behavior.
- This phase preserves the local backend. It does not establish model-answer
  accuracy or certify every possible device, locale or accessibility service.
