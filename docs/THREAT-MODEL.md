# naadan.ai threat model

This document describes the Windows desktop application, its optional local HTTPS
phone bridge and Android client. It also covers the existing local tool, preview,
update and optional app-connection boundaries that phone activity can reach.
It records protections and remaining risks; it is not a claim that the app or
its dependencies are free of vulnerabilities.

## Assets and security goals

| Asset | Goal |
| --- | --- |
| Chats, drafts, partial responses, approved memory and backups | Keep local data private; preserve it across failures and pairing maintenance. |
| Project files, Work results and saved Sites versions | Restrict access to approved roots; avoid traversal, reparse-point escape and unintended overwrite or execution. |
| Phone bearer credential and QR/code | Prevent unauthorized phone API access; permit explicit revocation without changing the TLS certificate. |
| Phone TLS private key, certificate and Android pin | Authenticate the intended laptop before sending the credential; fail closed on pin or validity failures. |
| Saved app-connection credentials | Protect stored secrets and restrict their use to supported, explicitly requested provider operations. |
| Desktop release verification key and signed payload | Accept only verified release metadata and exact verified payload content; preserve rollback verification. |
| Desktop responsiveness and finite memory, sockets, threads and disk | Bound remote resource consumption and keep slow file exports from monopolizing bridge state. |

Chats, project files and backups are ordinary local files, not an app-encrypted
vault. Windows phone identity data is protected with the current user's DPAPI;
the TLS key projection is password-encrypted. Android saves pairing and pending
requests using Android Keystore-backed AES-GCM. These measures do not defend
against an attacker already controlling the logged-in Windows user or unlocked
phone. The non-Windows identity helper used by tests does not offer persistent
DPAPI-equivalent storage; the desktop product remains Windows-only.

## Trust boundaries

```mermaid
flowchart LR
    LAN[Untrusted local network] --> TLS[Bounded TLS admission]
    TLS --> Auth[Bearer authentication and request checks]
    Auth --> API[Fixed phone API]
    API --> State[Short protected state operations]
    API --> Files[Bounded saved-file reads and exports]
    Model[Untrusted local model output] --> Tools[Validated tools and UI-issued grants]
    Tools --> Roots[Approved folder roots]
    Provider[Untrusted provider response] --> Plugin[Bounded supported app operations]
    Package[Untrusted update archive] --> Signature[Signed manifest and payload verification]
```

- **User to pairing identity:** copying/scanning a code conveys a secret bearer
  credential and exact certificate fingerprint. The user must obtain it from the
  intended laptop. Pairing codes must not be posted, logged or shared as normal
  screenshots.
- **Network to laptop:** only the enabled private/loopback IPv4 listener is used.
  Authentication is required before a request body is read or routed. TLS and
  header parsing still happen before application authentication and therefore
  have their own capacity/time bounds.
- **Desktop to phone:** Android checks the exact leaf certificate fingerprint,
  certificate validity and TLS session before sending authorization. Saved
  identity is not replaced merely because another host answers. Address discovery
  checks the existing pin; there is no unauthenticated token advertisement or
  separate UDP discovery listener.
- **Phone to application services:** possession of the shared phone credential
  grants the existing phone API's chat/history/preferences/Sites capabilities.
  It is not a per-device or per-operation capability system. Desktop maintenance
  actions, signing identities and arbitrary operating-system commands are not
  exposed as new phone endpoints.
- **Model/provider content to actions:** generated text and loaded app data are
  untrusted. Tool schemas, fixed operations, folder policy and UI-issued grants
  control actions. A model cannot issue its own approval token. Teaching visuals
  are bounded inert data; local preview content is treated as untrusted code.
- **Release files to executable installation:** the built-in public verification
  key, signed metadata and verified file contents form the update trust boundary.
  The phone pairing identity is separate from the desktop release signing identity.

## Attackers, mitigations and residual risk

| Attacker or failure | Existing and Phase 3 mitigations | Remaining risk |
| --- | --- | --- |
| LAN attacker guessing credentials or opening slow connections | TLS; constant-time token comparison; authentication before body reads; bounded sockets, pre-authentication/TLS concurrency, source-IP request rates, escalating failed-authentication lockouts and bounded source-state storage. | A hostile LAN can still consume bandwidth, fill bounded slots or cause temporary denial of service. Per-IP limits share a budget across phones behind one source address and are not a distributed-attack defense. |
| LAN attacker impersonating the laptop or redirecting requests | Exact certificate pin and validity checks before authorization; private numeric address validation; no redirect following; re-pairing required for a changed certificate. | A user who scans an attacker's code establishes trust in the wrong device. Compromised endpoint keys, QR disclosure and hostile local software remain outside TLS's protection. |
| Malicious website, cross-origin script or DNS rebinding | Bearer header authentication; reject any Origin header; exact allowed Host; fixed relative paths without scheme, query or fragment; unsupported methods rejected; no permissive CORS policy. | A stolen bearer credential permits access from a non-browser client. Browser protections do not replace token secrecy, pinning or endpoint security. |
| Malformed authenticated request | Bounded body, content-length/content-type validation, no chunked transfer, JSON-object validation and fixed routing. Generated parser cases protect rejection behavior. | An authorized phone can request permitted expensive operations. Limits reduce impact; they do not provide workload isolation equivalent to a separate operating-system account. |
| Malicious or mistaken model output | Tool argument schemas; project allowlist; reject protected metadata, alternate streams, ambiguous/reserved Windows names, links and junctions; UI-issued grants for controlled actions; bounded inert diagrams. | Models may give wrong answers or unsafe advice. Files can change between a path check and later I/O; folder validation is not a kernel-enforced filesystem sandbox. |
| Malicious saved Site or preview content | Checked saved versions, bounded file sets/export sizes, local browser worker, blocked external preview traffic and service workers, existing process cancellation/Job Object limits. | Browser or parser vulnerabilities remain possible. Exported files remain untrusted when opened outside the controlled preview. Automated visual checks do not prove semantic safety. |
| Malicious update package | Ed25519 verification with the existing public key; duplicate/path/device-name checks; bounded metadata/file count/size; exact archive inventory; size and SHA-256 content verification; checked rollback. | A compromised trusted signing key or vulnerable correctly signed code can still be accepted. Dependency and operating-system vulnerabilities are separate risks. |
| Malicious plugin response or service | Fixed supported provider operations; HTTPS; redirects refused; response size/type checks; cancellation; secret redaction; provider credentials scoped by their owner. Loaded data cannot grant tool permissions. | Providers see explicitly requested traffic. Provider account compromise, overbroad tokens and prompt injection in returned text remain risks; read-only access can still disclose sensitive data to the local conversation. |
| Lost or compromised phone | Device-bound encrypted storage; explicit laptop credential rotation revokes the old shared token; renewal/pairing messages preserve the pin boundary. | All paired phones share one bearer credential. There is no selective per-phone revocation, remote wipe or protection while the phone is unlocked and controlled by an attacker. |
| Faults during identity maintenance or application recovery | Atomic protected identity persistence; fail-closed validation; explicit renewal; preserve existing chats and drafts; safe error surfaces. | Disk, OS account or Keystore failure can require manual recovery. Backups and identity material are sensitive and need the user's normal device-access protections. |

## Bridge resource and protocol policy

The bridge retains HTTP/1.0 with a single request per TLS connection and an
explicit close. HTTP/1.1 keep-alive was not enabled: idle authenticated sockets,
request pipelining, body-framing ambiguity and response-boundary reuse would need
additional per-connection request/time budgets and parser tests. Releasing a
pre-authentication slot after successful authentication does not justify letting
an idle connection retain a total transport slot indefinitely.

Phase 3 bounds the bridge to eight total TCP connections and four concurrent
unauthenticated connections, including TLS handshakes. The old and replacement
listeners share these budgets during an address change. Each source has a
60-request/second bucket with a burst of 120. A separate matching TCP-attempt
bucket is checked before TLS, including attempts that never send a valid HTTP
request. Five consecutive failed credentials
start a one-second lockout; later failures after cooldown double the delay up to
300 seconds. Blocked requests do not extend that cooldown; successful
authentication resets failures. Source tracking is bounded to 1,024 entries,
with idle entries expiring after 600 seconds. Exhausting the source table rejects
new sources rather than allocating unbounded memory. HTTP throttling uses a bounded
`Retry-After` response; failed transport admission can close before an HTTP reply
is possible. Source IP addresses are used in memory for enforcement, not written
to the local security log. These controls are process-local; restarting the bridge
is not a persistent account-lockout mechanism.

Shared locks protect token/connection state, admission and mutations. Slow saved
file reads, ZIP creation and response transmission are not performed under the
global bridge state lock. Atomic mutation/task-admission checks remain protected;
the change is not permission to concurrently modify an active task's inputs.

Authentication and rate checks precede body reads. The credential generation
captured at authentication is checked again under the state lock before route
admission. A request already reading a bounded body when rotation happens can
finish that read, but cannot admit new model work or write its conversation under
the revoked generation. Work already admitted before rotation can continue.
There is no claim that rotation can retract response bytes already delivered or
that the state lock remains held across untrusted network reads.

The existing firewall helper remains scoped to the application, selected network
interface, TCP port and local subnet. It can target the selected interface on
either Windows network profile; it is not an unrestricted public-internet rule.
No new listener, public tunnel, telemetry service or paid API is introduced.

## Credential rotation and certificate renewal

The desktop's **Rotate phone credential** action changes the shared bearer token
and preserves the certificate, key and fingerprint. Existing tokens stop working;
the user refreshes each phone with the new code from the same laptop. A code with
the same certificate pin is a credential refresh. No failed request, status poll
or discovery probe can authorize a pin replacement.

The desktop warns when certificate expiry is within 30 days. Renewing the
certificate is an explicit local maintenance action, and its new fingerprint
requires clear re-pairing on the phone. Expired certificates are not accepted as a
connectivity workaround, and certificate errors do not enable HTTP or a trust-all
TLS fallback. Token rotation is separate from renewal; desktop chats, drafts,
approved memory, app connections and the desktop release signing identity remain
unchanged. Same-pin refresh preserves phone state. After explicit new-pin
confirmation, Android clears the previous identity's local cache; it blocks
replacement while unsent work exists. Laptop chat history remains saved.
See [PHONE-BRIDGE.md](PHONE-BRIDGE.md) for the exact steps, unchanged record-format
migration and failure-recovery behavior.

## Privacy-safe diagnostics

The local `<profile>/logs/phone-bridge.jsonl` log rotates at 256 KiB with three
backups and contains only structured event types, status codes and bounded counts.
It does not contain source addresses, URLs or paths, request or
response headers/bodies, bearer tokens, pairing codes, chat text, raw exception
values or tracebacks. Its rotation bounds disk use; it is not encrypted or a
tamper-evident audit trail. An attacker controlling the local user can read,
delete or fabricate local logs. Lack of a log entry is not proof that no attack
or failure occurred.

## Verification and limitations

Regression tests retain the existing authentication, host/origin, certificate,
path, signed-update and body-size checks. Phase 3 adds brute-force, lockout,
rotation/expiry, concurrency and privacy-log cases. Hypothesis tests exercise
bounded request-parser, FolderPolicy and release-manifest/path inputs; Android
tests generate supported-path cases without relaxing its allowlist. A generated
test corpus is not exhaustive fuzzing and does not prove that all parser states
or filesystem races are safe.

The phase results report records the tests actually run and their counts. Hosted
CI, physical-phone/Wi-Fi behavior, administrator firewall changes, real-model
answer quality and GPU execution must be reported separately when not exercised.
Optional provider traffic remains explicit. This phase adds no app-runtime
internet access and does not claim to resolve unrelated dependency risks.
