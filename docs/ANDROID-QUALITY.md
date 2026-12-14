# Android build, trust and device checks

## Screen and storage ownership

`MainActivity` is a lifecycle shell. `MobileSession` owns its collaborators
for one activity instance, and `MobileState` holds presentation state. Chat,
transcript rendering, request transport, history, outbox, connection/pairing,
preferences, navigation and Work-result presentation have separate owners.
`SitesScreen` remains its existing independent page. Layout XML covers the shell,
composer and shared controls; dynamic messages and diagrams remain native views.

`AppPreferences` is the sole production `SharedPreferences` access boundary.
Existing namespaces, keys, synchronous recovery writes, encryption aliases and
files are retained. Pairing and pending requests still use Android Keystore;
this extraction does not re-pair a phone or migrate production records.

Visible labels and typed client errors resolve through Android resources.
Backend-provided text stays data. Shared controls have at least 48dp interactive
targets; large text stacks action rows and wraps spinner labels. Selected light
and dark appearance also applies to dialogs and popup contexts.

## Supported SDK configuration

Phase 4 uses `compileSdk = 37`, Android Gradle Plugin 9.1.1 and the existing
checksum-pinned Gradle 9.3.1 wrapper. AGP 9.1.1 supports API 37.0 with that Gradle
version and SDK Build Tools 36.0.0. See the
[official AGP compatibility table](https://developer.android.com/build/releases/agp-9-1-0-release-notes).

`minSdk = 26` retains the existing Android 8+ device support and the app's API 26
file operations. Raising a minimum SDK would unnecessarily remove supported
phones; it is not a substitute for targeting a current platform.

`targetSdk = 37` enables Android 17 local network protections. On Android 17
and later, **Connect → Allow local network access** requests
[`ACCESS_LOCAL_NETWORK`](https://developer.android.com/privacy-and-security/local-network-permission).
The app checks the current grant before using the saved connection or discovering a
laptop. Earlier versions of Android skip this permission. Background refreshes
never request access.

Denial or revocation leaves encrypted pairing, cached conversations and drafts in
place. Granting access allows the app to check the saved laptop again. Pasted codes
and pending messages still require an explicit action. A grant does not establish
trust in a laptop. The HTTPS client still requires the saved certificate pin and
credential. If Android stops showing its prompt, use **Open app settings** to
review Permissions and return to the app.

## Release optimization and signing

Release builds enable R8 code optimization/minification and resource shrinking
with `proguard-android-optimize.txt`. The small checked-in ProGuard file retains
source line metadata and three MainActivity compatibility methods used by the
existing release review instrumentation. Manifest/XML entry points use AGP's
generated keep rules; the application package is not blanket-kept.

The existing PKCS12 path, alias and environment-based password remain unchanged.
Ordinary release builds retain that signing configuration. CI uses the explicit
`-PunsignedRelease=true` switch to verify a shrunk **unsigned** APK without a
private signing identity. It does not generate, replace or infer an identity and
does not create a production-installable update.

```powershell
.\gradlew.bat -PunsignedRelease=true :app:testDebugUnitTest :app:lintDebug :app:lintRelease :app:assembleRelease --no-daemon --console=plain --warning-mode=fail
```

Inspect `app/build/outputs/mapping/release/` alongside the unsigned APK when
reviewing optimization. Keep release mapping files with the corresponding build
to make future crash traces retraceable. R8 configuration follows
[Android's optimization guidance](https://developer.android.com/topic/performance/app-optimization/enable-app-optimization).

## Wrapper verification

The checked-in `gradle-wrapper.jar` SHA-256 is:

```text
b3a875ddc1f044746e1b1a55f645584505f4a10438c1afea9f15e92a7c42ec13
```

It matches the official Gradle 9.3.1 wrapper checksum. The existing complete
distribution checksum also matches the
[official release checksum list](https://gradle.org/release-checksums/).
Both Android CI jobs run the SHA-pinned `gradle/actions/wrapper-validation`
before any Gradle execution. `setup-gradle` also includes wrapper validation;
the explicit step makes the required check visible. Neither check replaces
source review of build-script changes.

## JVM trust and validation tests

Existing URL/path/recovery tests remain in place. Additional JVM tests exercise
private-address range edges, malformed origins, credential syntax and same-pin
refresh behavior. The extracted `PinnedTrustManager` still checks leaf validity
and compares its exact SHA-256 fingerprint before the client sends credentials.
There is no chain/host fallback that accepts a different leaf.

Its tests parse four actual public X.509 DER fixtures: a valid paired leaf,
another valid leaf, an expired leaf and a future leaf. Only public certificates
are stored under `src/test/resources/`; no private key or production credential
was written. These tests exercise trust-manager decisions, not a live Android
TLS handshake.

## Isolated instrumented CI

`-PciAndroidTest=true` selects `QualitySmokeInstrumentation` and a debug package
with the `.quality` application-id suffix. The runner refuses to modify storage
unless that suffix is present. Production companion data and signing are not
used. The default release test runner remains `MobileReviewInstrumentation`,
whose existing richer laptop-fixture tests are preserved.

```powershell
.\gradlew.bat -PciAndroidTest=true :app:connectedDebugAndroidTest --no-daemon --console=plain --warning-mode=fail
```

The backend-free quality runner verifies Android Keystore-protected pairing and
pending-request persistence, safe same-pin refresh, explicit pending removal and
encrypted draft recovery. It clears only its isolated fixture, then opens the
unpaired activity and invokes `LayoutReviewChecks` for readable labels, touch
targets, configured font scales and day/night component views.
`MobileScreenReviewChecks` exercises the actual Chat/Work screens, unsent drafts,
cached preferences/results, retry controls and narrow preferences selectors.
`SitesRecoveryReview` exercises authentication-failure recovery without losing
the saved request identity.

The SHA-pinned emulator CI job uses an ephemeral API 36 x86_64 device, first at
normal font/day mode and then at font scale 2.0/night mode. Each run exports its
instrumented XML results separately. Settings writes belong only to that CI
emulator. These checks do not imply physical-phone testing, hosted CI success,
or that a release installation has been exercised. The phase results report
must distinguish configured checks from checks actually executed locally.
