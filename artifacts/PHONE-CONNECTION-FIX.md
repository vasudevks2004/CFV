# Phone connection repair and interface update

## Confirmed initial diagnosis

The user reported **"It cannot reach the laptop."** Read-only inspection of this laptop found two reachability blockers:

- No active phone-service listener was present on the phone port during the initial inspection. The previous service required activation and was off after app restart.
- The Wi-Fi adapter used **192.168.1.39** on a **Public** Windows network profile. An enabled, explicit inbound TCP **Block** rule matched the exact windowed Python runtime used by naadan.ai and covered **Any** local port, including **8765**. No matching naadan.ai phone allow rule was present.

The captured read-only firewall result is `.runtime/phone-network-before.json`: `blocked=true`, `allow_rule=false`, `repair_needed=true`, subnet `192.168.1.0/24`, port `8765`, profile `Public`, administrator `false`. Its `Remaining` port ranges describe the helper's proposed exclusion, not an already-applied change. Inspect mode does not modify firewall rules.

These findings explain a failure before phone authentication or certificate checking can complete. A laptop-only HTTPS or emulator/USB-forwarding test does not establish Wi-Fi reachability from a physical phone.

## Implemented connection changes

- **Connect phone** is available from the desktop header. It opens a guided setup flow, prepares the service, checks authenticated HTTPS locally and inspects Windows network access.
- Wi-Fi interfaces are preferred over virtual adapters. Advanced address, port, pause and pairing-reset controls remain available without dominating the normal flow.
- The guide provides **Fix Windows connection** when repair is needed. It explains the required Windows administrator prompt and rechecks after a successful repair.
- Windows pairing identity is now protected with the current user's DPAPI and reused across ordinary app/laptop restarts on the same address. Once enabled, access restarts with the app. Pausing access retains trust and disables automatic activation; **Forget paired phones…** resets it. An IP change creates a new identity; a changed port requires an updated connection URL. Expired or unopenable protected identities require an explicit reset.
- The phone continues to verify the exact paired TLS certificate fingerprint. This repair does not bypass certificate checking, accept public internet endpoints or expose desktop tools/plugin credentials.

## Scope of the Windows repair

The helper derives a task-owned allow-rule name from the exact runtime path, selected local address and port. The allow rule is restricted to that runtime, TCP phone port, selected local address and current Wi-Fi subnet. It supports the existing Public or Private network profile without reclassifying the network.

For an applicable, locally managed runtime-specific TCP Block rule, it removes only the selected port from that rule's blocked port ranges. Other ports remain blocked; a rule covering only that port is disabled. Domain-authenticated networks, managed rules and unsupported profile/port forms are refused for administrator review.

Before changing rules, the helper records its intended changes under `data/phone-network/`. It attempts to restore changed blocks and remove a newly created allow rule if the operation fails. It does not turn off Windows Firewall or add an unrestricted allow for all Python traffic.

## Repair application status

**Applied and verified through the Windows administrator repair.** The laptop changed networks during the task: its current Wi-Fi address is **192.168.24.143**, subnet **192.168.24.0/22**, still Public. The current pre-repair inspection is `.runtime/phone-network-current-before.json`.

The repair returned `ok=true`, `blocked=false`, `allow_rule=true`, `allow_rule_valid=true`, `repair_needed=false`. Backup: `data/phone-network/29f1cd6e-12ca-43bc-b959-e0d4e75d33f8.json`. A follow-up rule inspection confirmed the runtime-specific TCP block remains enabled for `1-8764,8766-65535`, and its UDP block remains enabled for Any port. The task-owned allow is enabled for the exact runtime, local address and TCP 8765, restricted to the current subnet. The network remains Public.

The real desktop app's actual `.runtime/Python312/pythonw.exe` process was verified listening on `192.168.24.143:8765` during the live test. Phone access was enabled in the app's saved settings, so it can restart on this address when naadan.ai reopens. The physical phone needs a fresh pairing code because the address and initial saved identity changed. Reopen the desktop shortcut and keep its window open while using the phone.

## Interface and Android update

The desktop and phone use a consistent neutral dark/light palette, more compact navigation, a clearer composer and direct connection status. Chat and Work, confirmed deletion, Stop, saved history and both native widgets remain part of the app.

Android **version 1.1.0, version code 2** was built and verified with package `ai.naadan.mobile` and the existing release signing certificate. It installed successfully with `adb install -r` over the emulator's existing app, without uninstalling it. The final APK details are in `ANDROID-APK.json`. Signature SHA-256: `7dc8512132cf1f135c28568a45884f40edb0c73c240a89a0ed6ca8b27d8811ce`.

## Verification status and limits

- Final Python regression suite: **172 passed**. This includes real DPAPI identity persistence/tamper recovery, a new bridge instance retaining pairing, authenticated native check-ins, setup readiness and denied-repair behavior, automatic service restoration and explicit pause, exact firewall filter scope, and preserved blocked ports. Ruff and mypy passed for all 34 app source files.
- The final signed Android update passed **20 device-side checks** for TLS pin rejection, encrypted pairing, Work, idempotency, history, deletion and both widget providers. Inference in this isolated review uses an explicitly labeled local fixture. The release lint report has **0 errors, 36 warnings**; warnings are not represented as a clean lint report.
- Native Qt visual review covered dark/light welcome and chat, compact layout, and Work. Native Android visual review covered light Work, dark Chat, and Connect. Screenshots are in ignored `artifacts/screenshots/`. Prior widget placement evidence remains in `MOBILE.md`; this update rechecked provider registration and actions through native tests.
- **Passed:** a native Android emulator reached the running production laptop app at `192.168.24.143:8765` with authenticated, pinned HTTPS. All ADB reverse mappings were removed before this check. Both the laptop's verified HTTPS self-check and the native Android status request passed. This read-only check did not generate or delete user conversations or overwrite the emulator's saved fixture pairing. Closing the desktop app stops this listener; the app must stay open for phone access.
- A physical phone is unavailable for this update's verification at the time of the report. Physical Wi-Fi connection success remains unverified. Emulator or localhost checks should be labeled as such.
- If Windows administrator permission is declined or the network is managed by policy, the app should report that the repair remains incomplete. Guest Wi-Fi isolation or a phone using another network can still prevent reachability even after a local firewall repair.
