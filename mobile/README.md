# naadan.ai for Android

The Android companion provides Chat, Work, conversation history, confirmed chat deletion and two native home-screen widgets. Your laptop runs the local model and stores the conversation history. Keep the laptop awake with naadan.ai open, and connect both devices to the same Wi-Fi.

## Install and pair

1. Transfer `dist/naadan-ai-android.apk` to your Android phone and open it to install. Android may ask you to allow installation from the file source you chose. This is a locally signed APK, not a Play Store listing.
2. Reopen the updated laptop app. Open **Settings → Phone & home-screen widgets**.
3. Choose your laptop's Wi-Fi address and click **Enable phone access**. The listener is off at startup.
4. Scan the QR with your phone camera to open the installed app. Alternatively, copy the connection code into the phone app's **Connect** screen and tap **Connect & verify**.
5. Enabling phone access again creates a new code and laptop certificate. Reconnect the phone with that new code. **Stop phone access** revokes the current connection.

For USB installation with Android debugging already authorized:

```powershell
pwsh -File scripts/install-phone.ps1
```

The helper selects one authorized physical Android device, or accepts `-Serial` when you deliberately choose a device. It does not uninstall an existing app to bypass a signing conflict. No physical phone was connected during delivery; installation was verified in an Android emulator.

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

Phone traffic uses HTTPS with the exact laptop certificate fingerprint from the pairing code. Tokens are never sent in HTTP query strings or server logs. The phone protects its connection credential with Android Keystore AES-GCM, and app backup/device-transfer rules exclude app data. The laptop's generated TLS private key is encrypted on disk with a temporary in-memory password.

The listener binds only to the chosen private/loopback IPv4 address. It has no anonymous browser/CORS access, model-selection endpoint, filesystem tools or shell. Chat bodies, response sizes, history and concurrent requests are bounded. Desktop and phone inference share the same Ollama client and GPU lock; the app prevents conflicting task starts and service reconfiguration during a phone task.

If connection verification fails, keep the laptop awake, select its Wi-Fi interface, check that both devices share the network, and verify Windows permits the app on the private network. Some guest Wi-Fi networks isolate devices. The laptop-only address `127.0.0.1` is intended for USB forwarding/testing rather than ordinary Wi-Fi pairing.

## Build and verification

The app targets Android API 36 with minimum API 26 (Android 8). It uses native Android views and AppWidgetProvider/RemoteViews rather than a web shortcut. An iPhone/WidgetKit package is not included in this Windows build.

```powershell
pwsh -File scripts/build-mobile.ps1 -JavaHome 'C:\Program Files\Java\jdk-24'
```

The build uses pinned Gradle/Android plugin versions, verifies the Gradle distribution checksum, creates a local signing identity and verifies the final APK signature. Signing material stays in ignored `data/android-signing/`; its password is protected with Windows DPAPI for the current user. Preserve that signing identity for updates.

Validation evidence and exact limits are in `artifacts/MOBILE.md`. No physical handset or iPhone compatibility certification is claimed.
