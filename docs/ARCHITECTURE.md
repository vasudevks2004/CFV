# naadan.ai architecture

The Windows process owns the local model connection, conversation database and
workspace. The Android app sends requests to an explicitly enabled phone bridge
on that computer. The bridge, desktop UI and local workers run their requests
through the application's storage and task services.

```mermaid
flowchart TD
    Desktop["Windows desktop (PySide6)"] --> Services["Chat, Work and Sites services"]
    Phone["Android app and widgets"] -->|Pinned HTTPS and pairing token| Bridge["Phone bridge"]
    Bridge --> Services
    Services -->|Loopback API| Ollama["Ollama and local models"]
    Services -->|Conversations and task state| DB[(SQLite)]
    Services --> Policy["Project folder and tool policy"]
    Policy -->|Approved operations| Files["Local project files"]
    Policy -->|Bounded process execution| Workers["Supervised local workers"]
    Phone --> Cache["Android Keystore-protected pairing and offline data"]
```

For example, a phone chat goes through the pinned bridge, which authenticates
the request before accepting its body. The phone can poll the job by its ID.
The desktop stores the conversation locally, and the Android app can display
its cached copy after a disconnect. A Work result becomes available to open
when the application records completion and saved output. A generated answer
alone does not establish that a file was written.
[Phone bridge](PHONE-BRIDGE.md) · [Threat model](THREAT-MODEL.md)

## Platform services

`local_foundry/platform_services.py` separates host-dependent operations from
the policies that call them. Windows account protection uses DPAPI and the
existing current-user identity. The process runner starts a Windows child
suspended, assigns it to a kill-on-close Job Object, then resumes it. Read-only
Windows UI Automation checks the target executable against the folder policy
before opening the accessibility tree.

On POSIX, helper processes run in a new process group for cancellation and
timeout. Saving or loading a Windows-protected connector credential and reading
a Windows UI Automation tree are unavailable. The portable phone identity holds
its record in memory for the lifetime of that identity object. TLS still needs
a certificate and an encrypted private-key file to configure its local listener.
These boundaries allow headless tests on other systems. The packaged desktop,
activation, tray behavior and firewall repair require Windows verification.
[Developing on non-Windows](../CONTRIBUTING.md#developing-on-non-windows)

## Desktop composition and compatibility

`local_foundry.app.Window` preserves the existing constructor and public access
points. It delegates composition to `ui/main_window.py`; it no longer contains
page construction or application workflows. The windowless
`python -m local_foundry.desktop` launcher remains a separate module.

```mermaid
flowchart LR
    Window[Window compatibility entry] --> Shell[MainWindow shell]
    Shell --> Views[Owned page widgets]
    Views -->|named intents| Dispatch[Sanitized UI dispatcher]
    Dispatch --> Adapters[Small Qt adapters]
    Adapters --> Controllers[Display-free controllers]
    Controllers --> Services[Existing local services]
    Services -->|queued signals| Relay[Concrete QObject receivers]
    Relay --> Dispatch
    Adapters -->|render state| Views
```

### Ownership

`ui/views/` contains Chat, workspace, images, memory, recipes and settings widgets,
plus the sidebar and header. Work retains its existing shared Chat/Work page and
saved-result panel. Sites and Plugins keep their existing public widgets, split
into smaller construction/presentation helpers. Phone access remains a modal
dialog. Navigation indexes, control names, visible text and draft behavior remain
compatible with the characterized window.

Views own controls and emit named intent signals. They do not reference the main
window or create backend services. `CompatBindings` exposes explicit widget
inventories to existing integrations; presentation state lives in a per-window
record. It uses ordinary partials rather than fabricated QObject methods.

`controllers/` holds chat admission/context/drafts, saved Work path checks,
settings use cases, approved memory mutations, recipe decisions and phone/close
validation. Controllers import no Qt modules, directly or through project
dependencies. Existing `Store`, `PluginManager`, `SiteJobs`, model clients and
folder/capability policies remain the underlying local services.

`ui/adapters/` reads controls, invokes these use cases and renders results. It is
the intentional Qt-dependent layer. Cross-thread events pass through concrete
`SignalRelay` and `JobRelay` QObject slots so delivery stays on the GUI thread.
Completed job relays release callbacks and schedule their own deletion.

### Failure handling

Expected validation and service failures retain their specific handling and
existing user messages. Unexpected failures are caught only at explicitly
reviewed application, Qt callback, request or worker entry points. Diagnostics
record a fixed event code and a bounded exception class name; they do not format
exception values, tracebacks, credentials or chat contents. Unexpected user
feedback uses fixed safe messages.

The allowlist in `pyproject.toml` names exact qualified entry functions. The
architecture checker requires metadata logging and a safe error surface at each
broad catch. A qualified, tested Sites error helper preserves bounded actionable
messages; a same-named function elsewhere is not automatically trusted.

Cancellation still attempts every registered callback synchronously, in order.
Unexpected callback failures are logged as metadata and propagated after cleanup;
real asynchronous cancellation entries catch them and publish safe feedback.
Cleanup does not use bare catches, `BaseException` catches or silent suppression.

### Mechanical gates

`python scripts/check_architecture.py` checks every production Python module under
`local_foundry/`, with no legacy size baseline or per-module size exemption:

- Module: at most 400 physical lines.
- Class: at most 300 physical lines.
- Function: at most 50 physical lines, including decorators.
- No bare, silent or `BaseException` catches or `contextlib.suppress` blocks.
- Broad catches only at reviewed boundaries, with logging and safe feedback.
- No direct or transitive project Qt dependency from controllers/presenters.

The guard has adversarial unit cases and a repository acceptance test. It runs in
the local check runner, pre-commit and both Python CI jobs. Characterization tests
were committed and passed before production extraction. Prompt, theme and plugin
request golden cases protect literal behavior in the smaller modules.

The release pipeline verifies the signed desktop manifest, then records file
checksums and a CycloneDX inventory of the supplied release assets. Release
signing, Android screen ownership and the verification summary have separate
guides. [Release trust](RELEASING.md) · [Android client](ANDROID-QUALITY.md) ·
[Verification summary](../artifacts/VERIFICATION.md)
