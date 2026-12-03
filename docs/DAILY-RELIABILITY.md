# Daily use, recovery and connections

This update keeps the desktop shell usable when local AI or the phone
connection is unavailable. Inference still runs on the laptop. A sleeping or
powered-off laptop cannot answer phone requests.

## Opening, closing and quitting

Open the existing **naadan.ai** desktop shortcut. Only one desktop owner opens
the active profile. A normal second launch requests that owner's window and
waits for its Qt thread to acknowledge handling the request. Requests received
during window construction are queued until the window callback is ready. A
duplicate background/login launch checks the existing owner without showing it.

If activation is not acknowledged within the bounded wait, a normal shortcut
launch reports that the existing window did not respond. It does not claim the
window opened, steal profile ownership or start another database writer. Wait
and try the shortcut again, or use the tray icon. Background duplicates log an
unconfirmed response without presenting an unexpected startup dialog.

This fixes a reproduced false-success path where connecting to a blocked owner's
pipe previously looked like a successful reopen. It does not establish the root
cause of the earlier long-running GUI stall; that cause remains unknown. Existing
work and unsaved-data protection still govern quitting and updates.

With the tray option enabled and a Windows notification area available,
closing the window hides it while phone access stays active. Use the tray's
**Open naadan.ai**, **Connect phone**, **Pause phone access** or **Quit naadan.ai**
actions. **Quit** stops the app and its phone listener. If the system tray is
unavailable, the window is not hidden as an inaccessible background process.

Settings provides the tray preference and an optional **Start with Windows**
control. Login launch is opt-in. Phone access is also opt-in and can be paused
without replacing the saved device identity.

Everyday settings now group appearance, answer preferences, connections, backups
and tray/startup controls. Technical runtime addresses, context sizes, optional
tool runtimes, verified updates and one-time API requests are under **Advanced
settings**. Chat remains the starting view; Work explains its plan-and-draft
capability separately from the advanced Project workspace.

## Answer style and saved Work

Each chat retains its answer profile and whether a framing question was asked,
resolved or skipped. A broad learning request can ask once. Suggested choices and
Skip prepare a draft; **Send** continues the original question. A new topic that
ignores the offer proceeds with the current defaults and does not trigger another
framing question. **Answer style · Change** edits approach, length, familiarity,
examples and diagrams. Only an explicit **Use for new chats** choice changes the
future-chat default. Existing chats and approved personal memory remain separate.
These profile records are included in database backup/restore and are shared by
the laptop and authenticated phone API. Android's protected cache preserves the
last received profile during a disconnection.

Work displays its current step and expandable list of actual progress events.
Generated drafting steps are labelled accordingly. Failed or stopped work leaves
unfinished steps distinct from completed ones. A saved **Open result** action
uses recorded completion and the matching result, with desktop opening the saved
file and Android viewing/copying the delivered text. A later ordinary Chat reply
does not replace the earlier Work result's identity. The phone does not pretend
that a laptop file has become a local phone document. Saved project files remain
separate from chat deletion and database backups.

Long native diagrams support **Expand** and **Collapse**. Collapsing a diagram
does not remove its steps or change full-message copying. Follow-up suggestions
remain drafts and preserve an existing unsent message.

## Drafts and interrupted responses

The desktop saves the current unsent draft, conversation and selected mode.
Responses are checkpointed while they stream. If the app stops abruptly, the
saved partial response remains visible after restart and is marked stopped.
The app does not claim that an interrupted model generation resumed exactly
where it left off.

Phone request identifiers and accepted task records are saved transactionally
with their messages. A retry of an accepted identifier retrieves that request
rather than generating a duplicate conversation. Interrupted phone work is
reported honestly; retrying as a new request is a deliberate action. Deletion
removes the chat and its related task data while retaining the protection
against silently replaying a deleted request.

Android adds protected local drafts and cached history. Its queued and pending
states must be distinguished from a message delivered to the laptop. Reopening
the phone app lets it recover saved state and check connectivity. Cached widget
status includes its last check; it is not continuous connectivity monitoring.

## Wi-Fi changes and trust

The Windows pairing identity is protected by the current account's DPAPI and
remains stable when the laptop's private IPv4 address changes. Existing v1
protected identities migrate without replacing their certificate or token.

On Android, rediscovery probes only the saved TCP port on the active Wi-Fi
subnet, with concurrency and time limits. The existing certificate fingerprint
must verify before credentials are transmitted. A new address is saved only
after the authenticated status request succeeds. No additional UDP listener,
public discovery endpoint or public model endpoint is introduced.

The upgraded Windows allow rule is restricted to the exact naadan.ai runtime,
phone TCP port, interface alias and current remote subnet. It permits address
changes on that interface and subnet. Moving to an unrelated subnet can still
require **Connect phone → Fix Windows connection** and Windows administrator
permission. Managed policy, guest-network isolation and a sleeping laptop can
prevent connectivity; the guide must report those conditions rather than
declare a verified phone connection.

Local connection checks use the same stored certificate pin before sending an
authorization header. They do not count as a native phone check-in. Forgetting
paired phones deliberately replaces trust and requires pairing again.

## Data location, backup and restore

On Windows, the default profile is the current user's Local AppData directory
under `naadan.ai`, separate from the source/build checkout. The development
override is `NAADAN_DATA_DIR`.

The first launch copies a consistent legacy SQLite database and protected
phone identity into an empty new profile. It retains the original files and
does not overwrite an existing destination database. Generated work files in
the original project folder are retained in that original folder.

Settings includes **Back up now**, **Restore…** and **Export…**. Database backups
use SQLite's backup API, include schema and integrity
checks, and are written atomically. Automatic daily backups retain a bounded
history. Restore stages and validates its input and saves a safety backup of
the current database before replacing it. Existing tasks must finish or stop
first.

Database backups cover chats, memories, drafts, settings and durable request
records. They do not bundle generated project files, model weights, Android
signing material or separately protected connector/phone credentials. JSON and
Markdown exports are readable chat copies, not full restore archives.

## Local model and app connections

History, drafts and settings remain accessible while Ollama is down. The app
checks the numeric loopback runtime, reports a useful state, and performs
bounded restart attempts with backoff. A missing or malformed runtime response
does not count as ready. No model is downloaded or switched to a cloud provider
as part of recovery.

Plugin credentials stay in memory unless **Remember this connection securely
on this Windows account** is explicitly selected after verification. Saved
credentials use current-account DPAPI. Reconnecting rechecks the provider's
account before use. Disconnecting forgets the saved connection. Closing the
desktop retains an explicitly saved connection for the next session.

The six provider connectors retain their existing read scopes. This update
does not add arbitrary external write actions or new provider OAuth app
registrations.

## Verification record

Historical scoped checks from the earlier daily-reliability update:

- **52 passed:** identity v1 migration, stable trust across host changes, real
  TLS with an old SAN at a new host, pin-before-authorization, rejected targets,
  strict interface/subnet firewall filters and connection-guide rechecks.
- **20 passed:** real WAL migration with a live source and special characters,
  preservation of source and existing destination data, corrupt-source failure,
  opt-in DPAPI storage/reconnect/tamper/forget, runtime recovery backoff, native
  Qt tray close versus Quit, single-instance ownership, restored desktop
  drafts/mode, an actual abrupt-process checkpoint, history while the model is
  unavailable and a live TLS task across `127.0.0.1 → 127.0.0.2` without replay.
- Scoped Ruff and mypy checks passed. These tests use temporary profiles and
  clearly labeled local model/provider fixtures; they do not access live
  provider accounts or move the user's real AppData.

The parent release report must record the final complete suite, Android build,
native checks, installer checks and any real firewall repair separately. A
physical-phone sleep/wake, Wi-Fi-change and force-close review, and a week of
ordinary daily use, remain field acceptance checks. Automated fixtures and an
emulator must not be represented as that physical-device evidence.
Windows reboot/login acceptance also remains a field check until an actual
reboot is observed and recorded. The 1.3.0 framing, UI and reopen changes need
their own final release validation record; the historical totals above do not
stand in for it.

## Physical-phone acceptance checklist

Status: **not performed by the automated checks**. Use a disposable test
conversation and make a verified backup before testing recovery. Record the
date, device/Android version, app version, expected result and observed result.

| Check | Expected result | Field result |
| --- | --- | --- |
| Close the desktop window | Window hides to tray; the awake laptop still answers the paired phone | Not yet recorded |
| Quit from the tray, then reopen | Phone reports unavailable during Quit; access and saved drafts return after reopening | Not yet recorded |
| Restart Windows with login startup enabled | One background owner starts; opening the shortcut brings it forward | Not yet recorded |
| Sleep and wake the laptop | Phone reports unavailable during sleep and reconnects after the laptop and network recover | Not yet recorded |
| Force-close the phone during a response | Saved conversation/request is recovered on reopen; retry does not create a second request | Not yet recorded |
| Interrupt Wi-Fi and restore it | Cached content remains readable and delivery state stays honest | Not yet recorded |
| Change the laptop's IP on the same subnet | The existing trusted identity verifies at the new address | Not yet recorded |
| Move both devices to another Wi-Fi | The guide requests only the new scoped Windows repair if needed; the TLS identity is retained | Not yet recorded |
| Queue a draft while disconnected | It stays on the phone until an explicit Outbox Send action; Discard never sends it | Not yet recorded |
| Restore a test backup | Restored chats match the snapshot; a safety backup preserves the pre-restore state | Not yet recorded |
| Upgrade and roll back the desktop release | Verified release files switch; current profile and recovery backup are retained | Not yet recorded |

For seven days of ordinary use, record sessions and issues rather than marking
the week complete in advance. Acceptance requires no lost saved draft or
accepted message, no duplicated accepted request, a successful backup restore,
working Stop and understandable recovery from every disconnection exercised.
Performance should be recorded from actual local-model output on the laptop,
including cold-start and warm-start timings separately.
