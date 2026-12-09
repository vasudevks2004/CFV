# Desktop composition and compatibility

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

## Ownership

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

## Failure handling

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

## Mechanical gates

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

No runtime network permissions, authentication rules, signing identity, model
backend or paid service was added by this refactor. CI and dependency downloads
remain development activities; hosted CI and physical-device validation must be
reported separately from local results.
