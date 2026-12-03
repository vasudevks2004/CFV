# naadan.ai 1.3.0 usability update

## Changes

- Per-chat answer preferences: one useful framing question for broad learning requests, natural-language feedback, Skip, and persistent resolution. Specific instructions and code/JSON-only requests take precedence. The editor supports approach, length, familiarity, examples and diagrams. New-chat defaults require an explicit opt-in and remain separate from approved memory.
- Chat is the starting point. Work shares the composer, explains its drafting scope, and shows actual step events and a validated saved-result action. Everyday settings are separate from Advanced controls. Suggestions preserve existing drafts. Long native diagrams can expand without losing steps or copy content.
- Desktop reopening requires a bounded acknowledgement from the existing window owner. Blocked owners produce a clear failure instead of false success; active work is never killed or replaced. The original long-running GUI stall has not been conclusively traced.
- Android includes the same per-chat controls, encrypted offline preference cache, draft protection, compact diagrams and a separate saved Work result view. Existing pairing and signing identities are retained.

## Application validation

| Check | Result |
| --- | --- |
| Python regression suite | **406 passed** in 147.62 seconds |
| Ruff / mypy | Passed; mypy checked 46 source files |
| Android release and test build | Passed; release 1.3.0, version code 5 |
| Android lint | 0 errors, 51 warnings |
| Native Android emulator | **106 checks passed**: authenticated TLS, wrong-pin rejection, encrypted pairing/cache, preferences, drafts, copy, saved Work result, history, deletion and widgets |
| Android process-death and offline recovery | Passed: draft, cached response, resolved preference and explicit unsent outbox survived; no automatic queued send |
| Native desktop layout review | Dark/light settings, framing, preferences editor, Work result, and 840-pixel compact window reviewed with disposable data |
| Native Android layout review | Both themes and 320 dp widths reviewed; light checkbox and dropdown contrast fixed and rechecked |
| Frozen executable | Windows Qt, icon, trust anchor, native diagrams, preference controls and Work result controls passed |
| Frozen app integration | Actual local inference over pinned HTTPS; preferences/history survived process restart, stayed isolated between chats, and respected Skip and JSON-only arithmetic |
| Installed desktop | 1.3.0 verified; existing shortcut target verified; hide to tray and shortcut reopening retained the same process; normal Quit ended it and the shortcut opened a new process |
| Direct laptop connection | Final Android build reached the installed laptop's Wi-Fi HTTPS listener with exact certificate verification and no USB forwarding; read-only status check |
| Scoped Windows network-rule refresh | **Incomplete:** inspection found no valid exact rule for this installed release/current subnet. The native Windows permission prompt was canceled; no refresh was applied. Direct HTTPS connectivity passed before this attempt. |

The suite includes persistence across database reopen, chat isolation and explicit new-chat defaults, later feedback, strict formats, skipped/ignored questions, deletion cleanup, real-process activation, stopped/failed Work, actual result access and draft preservation. Android used an API 36 emulator, not a personal phone.

## Delivered builds and preservation

Desktop **1.3.0** is installed at `C:\Users\vasud\AppData\Local\Programs\naadan.ai\releases\1.3.0-790128ac94be4594\naadan.ai.exe`; the existing Desktop and Start Menu shortcuts point there. Previous installed releases and the previous ZIP are retained. The source-folder and current app-data databases remain separate and intact. A verified pre-update SQLite backup was created before switching versions.

The signed desktop package is `dist/naadan-ai-desktop-1.3.0.zip` (307,846,704 bytes; SHA-256 `fcdb3b5a479ca01507c28cc715ade97f87c89bc83ff0c4bed2da25c07654f2eb`). All 5,353 payload files and the Ed25519 release signature verified. This local release signature is not Windows Authenticode.

The Android update is `dist/naadan-ai-android.apk`, **1.3.0 (5)**, 714,522 bytes; SHA-256 `2b177586324372cb80f7d9c567e7470dafb105f40e52a3d148d4bdc9dc62fb5e`. Its existing signing-certificate fingerprint remains `7dc8512132cf1f135c28568a45884f40edb0c73c240a89a0ed6ca8b27d8811ce`. The desktop package embeds this same final APK.

Before the installed app was reopened, integrity comparisons verified existing conversation/message/memory rows, connection/draft/preference settings and the protected phone and desktop signing identities. The installer leaves the complete profile in place. Draft-table persistence is also covered by the regression suite and the full preserved backup. No test chats were sent to the production profile; subsequent user activity is outside that before/after comparison.

Receipts: `DESKTOP-RELEASE.json`, `ANDROID-APK.json`, `USABILITY-INSTALLATION.json`, `usability-profile-preservation.json`, `frozen-usability-delivery.json` and `usability-validation.json`. Screenshot evidence is under `screenshots/usability-*`.

## Local-model quality, reported separately

The same controlled prompts were run against the real local **qwen3.5:4b** model. Raw before/after responses are retained in `usability-model-evaluation-before.json` and `usability-model-evaluation.json`. Generated examples were inspected and parsed for syntax; they were **not executed**.

- Framing was deterministic and made no model call. No repeated style questions appeared after resolution. JSON-only arithmetic returned exactly `{"answer": 42}`.
- After clarifying preference priority, the concise continuation shortened from 155 to 79 words and stopped adding code/review/practice. The remembered preference response shortened from 112 to 96 words, but still added an example despite examples being disabled.
- The Python lesson's main example and expected `10` were coherent. Syntax checks do not establish teaching accuracy or execution success.
- The Django comparison removed broken authentication code and the false dictionary-return description. It still used unwanted login references, excessive explanation and a misleading claim that redirects ensure users avoid an error page. These remain **model-quality failures**, despite application tests passing.

Reference behavior: [Django shortcut response types](https://docs.djangoproject.com/en/5.2/topics/http/shortcuts/) and [Python function return behavior](https://docs.python.org/3.12/tutorial/controlflow.html#defining-functions).

## Acceptance limits

No physical-phone installation, physical-phone Wi-Fi or home-screen widget test was performed for this release. An actual Windows reboot/login and a week of daily use remain unverified. The scoped Windows network-rule refresh still requires administrator permission; existing firewall policy was left in place after the canceled prompt. AI response correctness is not guaranteed. Optional browser/image runtimes and external app operations retain their existing scope; Work draft steps do not claim those actions were executed.
