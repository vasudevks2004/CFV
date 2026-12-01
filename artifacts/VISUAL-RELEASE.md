# naadan.ai 1.2.1 — inline visual explanations

The user's [shared render/redirect example](https://chatgpt.com/share/6b0ef2b2-8aec-83ee-be8c-e694d6c21e01)
is the reference for this update. Ordinary Chat can now place native flow cards
with rounded steps, arrows and outcome notes between its explanation and code.
This is separate from the existing advanced Mermaid/chart/math editor.

Desktop cards switch from horizontal arrows to vertical steps as available
space decreases. Android uses vertical native views. Both support dark/light
themes, literal text labels and exact full-message copying. **Show visually**
prepares a follow-up draft without sending it or replacing an existing draft.

The Django comparison has a reviewed illustrative flow: render returns the
rendered HTML to the existing request; the default temporary redirect returns
302 plus a Location header, and the browser makes another request. Example
paths are explanatory. No example request or project execution is claimed.
The reference was checked against [Django's shortcut documentation](https://docs.djangoproject.com/en/6.0/topics/http/shortcuts/).

General diagrams come from bounded model data. The app recognizes the exact
visual schema even if the model labels its fence `json`, and splits extra flow
groups into bounded cards without dropping topics. It does not run HTML,
JavaScript, external loads or tools from diagram data. Explicit code/JSON-only
and no-diagram requests skip automatic diagram normalization and the reviewed
fallback. A malformed block remains a safe text/code fallback.

Validation:

- Full Python regression suite: **319 passed**. Ruff passed; mypy found no
  issues in **43 source files**.
- Native Android release: **66 checks passed**, including visual validation,
  narrow dark/light layouts, arrows/notes and original message copying, plus
  the existing TLS, storage, Work, history/deletion and widget checks.
- Native Qt visuals were inspected at widths **300, 440 and 1000**, including
  long unbroken labels, note positioning and arrow spacing. Android native
  dark/light views were rendered and inspected from the disposable emulator.
- Two real local-model examples produced displayable diagrams after delivery
  normalization. Raw outputs are retained in `visual-model-smoke.json`. These
  are structural checks; the small local model still made factual and instruction
  errors in prose. Diagram support is not a correctness guarantee.
- Android build, signing and lint passed: **0 errors, 45 warnings**. The APK
  uses the existing signing identity and updates package `ai.naadan.mobile` to
  **1.2.1, version code 4**. The release APK is **703,922 bytes**, SHA-256
  `b0f8d86d05672513ab960f8b0ed5b26b1a3d9c0ba9227f95f1d3e6e2fe46a273`.

The signed Windows ZIP is **307,799,910 bytes**, SHA-256
`fcc4474244fc70f163cd7d22ddf2c231e670a516074b1975a913e9cc6fdb0f16`.
Its 5,353 payload files were verified against the signed manifest. The build's
required non-Python files are present, and the new lesson modules were confirmed
inside the frozen executable. The local Ed25519 signature is not Windows
Authenticode. Previous releases and the former ZIP under `dist/previous/` remain
available for rollback.

The installed release is **1.2.1-c70741a43bdddd69**. The existing Desktop and
Start Menu shortcuts now target it, and its window was opened and inspected.
The old application quit through its normal Settings control after a consistent
pre-update chat backup. The new installed executable's self-check constructed
an inline visual using Qt **6.12.0**. A separate actual frozen-app test generated
a local-model visual through pinned HTTPS and verified that history retained it
in a disposable profile; production conversations were not used for that test.

The new executable's scoped Wi-Fi rule was applied successfully: exact program,
TCP **8765**, **Wi-Fi** interface, remote subnet **192.168.1.0/24**. Inspection
confirmed `allow_rule_valid=true`, `blocked=false`, `repair_needed=false`.
Windows Firewall remains enabled. The native Android emulator reached the new
installed host at **192.168.1.47** with all ADB reverse mappings removed, using
only a read-only status request. Final details are in `visual-installed-check.json`.

No physical phone was attached. The APK is ready to install as an update, but
physical-phone installation and connectivity have not been certified by these
emulator checks. Only the disposable emulator and test server were stopped;
the user's updated desktop host was left running.
