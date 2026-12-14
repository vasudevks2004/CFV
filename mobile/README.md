# naadan.ai for Android

The Android companion provides Chat, Work, cached conversation history, confirmed chat deletion and two native home-screen widgets. Your laptop runs the local model. Keep it awake with naadan.ai running (the tray is enough), and connect both devices to the same Wi-Fi.

## Update, connect and pair

The update is **1.4.0, version code 7**, using the existing local release signing identity. Install `dist/naadan-ai-android.apk` over the previous app so its saved connection remains available. Current reliability, installer and teaching evidence is recorded in `artifacts/DAILY-RELEASE.md`.

1. Transfer the updated APK to your Android phone and open it to update naadan.ai. Android may ask you to allow installation from the file source you chose. This is a locally signed APK, not a Play Store listing.
2. Reopen the updated laptop app and choose **Connect phone** in its header. This opens guided setup and prepares the phone service on the laptop's selected Wi-Fi address. Keep both devices on the same Wi-Fi and leave naadan.ai open.
3. Let the connection check finish. If Windows access needs attention, choose **Fix Windows connection** and complete Windows' administrator prompt. The guide checks again after repair. The prompt is required by Windows to change its firewall rules; declining it leaves that repair unapplied.
4. When the guide is ready, scan its QR with your phone camera. Alternatively, choose **Copy connection code**, paste it into the phone app's **Connect** screen and tap **Connect & verify**.
5. The laptop guide reports a last-checked time after an authenticated phone request reaches it. A successful laptop self-check alone does not prove that your phone can reach it over Wi-Fi.

Pairing survives ordinary restarts and changing laptop addresses on the same Windows account. Once enabled, phone access restarts with naadan.ai. Foreground phone discovery checks the saved port only and verifies the exact trusted TLS pin before sending a token or saving a new address. **Find trusted laptop** performs a bounded wider search. A different Wi-Fi subnet can require a new scoped Windows rule. **Pause phone access** retains trust and prevents automatic activation; choose **Connect phone → Prepare connection** to enable it again.

Use **Advanced connection options → Forget paired phones…** to deliberately replace the pairing identity. A port change requires an updated connection URL. If Windows cannot unlock the protected identity, or its certificate expires, follow the reset instruction and pair again. Discovery does not bypass identity checks.

## Website projects on your phone

Open **⋯ → Sites · build a website** to create a project, describe revisions, inspect saved versions or restore a previous version. Generation and checks run on your laptop; real task events and **Stop** appear on the phone. Chat, Work and Sites protect each other's active tasks. Website title and revision drafts are saved in the phone's encrypted storage, separately from chat drafts. A connection interruption retains the same request identity for **Retry safely**; reopening never automatically sends an unconfirmed request.

An accepted build keeps its complete request encrypted until the laptop confirms a durable result. If it fails or stops, **Describe changes** restores the request when that draft is empty. A later draft stays intact, with **Recover build request** offering the earlier text for copying. **Latest build checks** shows actual check outcomes. If the laptop cannot save its final task report, Sites shows **saving** and its storage warning, keeps new tasks blocked, and offers **Check progress** without presenting an already completed task as stoppable.

**Preview** is a visual-only, offline phone view: scripts are disabled, external requests/navigation/downloads are blocked, and the preview never receives connection credentials. Test interactive behavior on the laptop. All three source files, including unchanged JavaScript, remain in **Save ZIP…**. Android asks where to save the checked export; saving a ZIP does not publish it.

## Offline drafts and learning

The compact **Chat / Work** control selects the mode. **New chat** stays in the header; **⋯** opens search, connection, deletion, Outbox and appearance controls. **Answer style ▾** edits this chat's answer length, familiarity, examples and diagrams in compact rows. The laptop stores the choice per chat; the phone keeps an encrypted cached copy. **Use for new chats** is an explicit opt-in. When a broad learning question needs framing, the assistant shows one question card with choices that prepare a draft. **Send** continues the original question, and **Skip** uses the default without asking again in that chat. A more specific instruction in a later message takes priority.

One state below the composer distinguishes laptop availability from the displayed transcript. **Live link ready · showing a saved copy · Refresh** means the connection works but the phone is still displaying its saved chat; tap to refresh it. Offline and AI-unavailable states use different wording. Finished Work steps collapse by default; **Show completed steps** restores every step, and **Open result** stays visible after a successful save.

Long diagrams start compact with **Expand diagram** revealing every step. Work shows actual planning/drafting/saving progress and offers **Open result** only after the laptop reports a completed save. The phone opens a delivered text copy; it does not pretend the laptop's file is stored locally.

Drafts, cached chats and the explicit Outbox are protected with Android Keystore and written atomically. Queued messages remain local until you choose **Send**; reopening the app does not silently send an old queue. Cached history stays readable without the laptop. Accepted requests retain their identifiers across interruption, so a retry can recover the existing result.

Concept questions inherit the laptop's **Step by step** teaching preference: definitions, examples, comparison tables, code explanations and review practice. Ordinary Chat can show native flow diagrams inside an answer, with rounded boxes, downward arrows and outcome notes. Steps stack vertically to fit the phone; the desktop also supports horizontal flows when space permits. These diagrams render locally without loading remote diagrams or running model-written scripts. The desktop's separate advanced **Explain visually** editor remains available for Mermaid, charts and math.

Code has its own copy action and tables scroll horizontally. **Explain simply**, **Show example**, **Show visually** and **Quiz me** prepare follow-up drafts without sending them or replacing an existing draft. See the [teaching guide](../docs/TEACHING-STYLE.md) for the visual format and its limits. The small local model can still make technical mistakes; formatting checks are not proof of factual accuracy.

For USB installation with Android debugging already authorized:

```powershell
pwsh -File scripts/install-phone.ps1
```

The helper selects one authorized physical Android device, or accepts `-Serial` when you deliberately choose a device. It does not uninstall an existing app to bypass a signing conflict. The original installation was verified in an Android emulator. Check the connection-fix report for the latest physical-device and update verification status.

## Add widgets

On the phone, open **Connect** and choose **Add workspace widget** or **Add quick ask widget**, then approve placement in Android's launcher. You can also long-press an empty home-screen area, choose **Widgets**, and find **naadan.ai**.

- **Quick ask:** opens a new conversation.
- **Workspace:** opens a new chat, recent chats or laptop connection controls. It shows the model and an explicit last-checked time. Status is cached rather than a claim of continuous connectivity.

Widgets do not display private messages. Both types were placed in the review launcher's home screen and their new-chat actions were exercised.

## Chat, Work and deletion

**Chat** streams a local-model reply through periodic authenticated job polling. **Work** creates a short plan, drafts each step and saves text artifacts under `projects/work/<task-id>/`. The phone shows actual step states and the result. Stop cancels the active response. Repeated network retries use the same request identifier to prevent duplicate submissions.

Work's phone workflow produces text, documents and code drafts; it does not browse, execute generated code or claim external actions occurred. The desktop also retains its separate Project tools and Build portfolio actions for controlled file changes and checks. Phone access does not expose those tools or app-plugin credentials.

Delete a conversation from the phone's History list or its open-chat toolbar. Android asks for confirmation. On the desktop, use **Delete chat** or right-click a saved conversation. Deletion removes its messages and full-text search entries; active tasks must finish or stop first. Saved Work files are separate artifacts and remain in the project folder after deleting their chat.

## Connection and privacy

Phone traffic uses HTTPS with the exact laptop certificate fingerprint from the pairing code. Tokens are never sent in HTTP query strings or server logs. The phone protects its connection credential with Android Keystore AES-GCM, and app backup/device-transfer rules exclude app data. On Windows, the laptop saves its pairing identity under the current account's DPAPI protection; the projected TLS private-key file is also encrypted. Pausing access does not discard that saved identity. Explicitly forgetting paired phones removes it.

The listener binds only to the chosen private/loopback IPv4 address. It has no anonymous browser/CORS access, model-selection endpoint, filesystem tools or shell. Chat bodies, response sizes, history and concurrent requests are bounded. Desktop and phone inference share the same Ollama client and GPU lock; the app prevents conflicting task starts and service reconfiguration during a phone task.

If the phone says it cannot reach the laptop, open **Connect phone** on the laptop first and use its checks. The guide separates service availability from Windows network access and offers the scoped repair when needed. Its advanced options let you choose another laptop interface or port. The laptop-only address `127.0.0.1` is intended for USB forwarding/testing rather than Wi-Fi pairing.

The Windows repair targets the exact naadan.ai runtime, phone TCP port, selected Wi-Fi interface and current remote Wi-Fi subnet. The rule accepts local addresses only on that interface, allowing ordinary same-subnet laptop address changes. It adds a matching allow rule and excludes that port from a matching local runtime-specific TCP block while preserving the remaining blocked ports. It keeps the network's existing Public/Private category and does not disable Windows Firewall. Managed/domain policies are left for their administrator. A backup of intended rule changes is saved under `phone-network/` in the app's local data folder (`C:\Users\vasud\AppData\Local\naadan.ai` on this laptop); the helper attempts to roll back its changes if repair fails.

If Windows checks pass but the phone still cannot connect, check that the laptop is awake and both devices use the same Wi-Fi rather than mobile data or different guest networks. Guest-network client isolation can prevent device-to-device traffic. If the error instead says the laptop identity changed, use a fresh code from this laptop rather than bypassing certificate verification.

## Build and verification

The app targets Android API 37 with minimum API 26 (Android 8). It uses native Android views and AppWidgetProvider/RemoteViews. An iPhone/WidgetKit package is not included in this Windows build.

On Android 17 and later, go to **Connect → Allow local network access** to reach your laptop. If access is off, you can read cached chats and edit drafts offline. Your pairing stays saved. If the prompt no longer appears, use **Open app settings** to change the permission.

```powershell
pwsh -File scripts/build-mobile.ps1 -JavaHome 'C:\Program Files\Java\jdk-24'
```

The build uses pinned Gradle/Android plugin versions, verifies the Gradle distribution checksum, creates a local signing identity and verifies the final APK signature. Signing material stays in ignored `data/android-signing/`; its password is protected with Windows DPAPI for the current user. Preserve that signing identity for updates.

The original mobile validation is recorded in `artifacts/MOBILE.md`. Current connection/UI update evidence and pending checks are recorded separately in `artifacts/PHONE-CONNECTION-FIX.md`. No iPhone package or certification is included.

The 1.3.0 preference/UI update, final signing identity, 106 native emulator checks, direct laptop Wi-Fi status check and remaining physical-phone acceptance limits are recorded in `artifacts/USABILITY-RELEASE.md`.
