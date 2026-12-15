# naadan.ai

naadan.ai is a local-first AI workspace for Windows with a paired Android companion. **CFV** is the GitHub repository name. **naadan.ai** is the product name shown in the desktop app, Android app and release files. Chat, Work and Sites use a local model served by Ollama.

Look under a release’s **Assets** for a desktop Setup and signed update ZIP or an Android APK when that release provides one. The verification summary records which builds and tests ran and where hardware or model results remain unverified. [Releases](../../releases) · [Verification summary](artifacts/VERIFICATION.md)

## Start on Windows

Double-click the **naadan.ai** desktop shortcut with the circuit-N logo. The 1.5.0 desktop build includes its Python/Qt runtime and opens history/settings even when local AI is unavailable. It checks and recovers the local engine in the background. Closing the window keeps phone access available in the tray; **Quit** stops it. Start with Windows is optional in Settings. Reopening waits for the existing window's acknowledgement; an unresponsive owner produces a clear message instead of silently starting another profile writer. Settings identifies the running version and build; an installed update shows **Update installed — restart to finish**. Restart saves drafts and waits for active work. No weights are pulled at startup. Advanced settings accepts only a numeric loopback Ollama address. Set it to the port used by your Ollama service. The examples below use the loopback address `127.0.0.1:11434`.

## Source checkout

**Naadan AI Preview on Windows** opens a separate profile in `%LOCALAPPDATA%\Naadan AI Preview\Profile`. If you have the Preview shortcut, use it to try Chat, Call and Dot. Keep the source environment in place because the shortcut uses its Python runtime. The regular Windows shortcut still opens the installed release. Preview skips automatic import of old chats and phone credentials. Updates and Windows login startup stay in the regular app.

**Windows chat preview.** In Chat and Assistants, scroll up to read while a reply is coming in. Select **↓ Latest**, press **Ctrl+End** with the transcript focused, or scroll near the bottom to follow again. Chat formats Markdown, code and diagrams when the reply finishes.

Choose **Read aloud** on a reply to start listening. **Stop** ends playback. Chat and Assistants use installed Microsoft desktop voices locally and only play replies you select. Malayalam text requires a matching offline desktop voice. If one is unavailable, the reply stays on screen. The quality of Malayalam answers also depends on the selected local model.

**Call Naadan in the Windows source preview.** Choose **Call** beside Send and select **Start call**. Hold **V** and release to send, or choose **Talk** and **Done speaking**. Each turn lasts up to 20 seconds. Naadan shows what it heard and speaks the reply. Recognition can make mistakes. Choose **Interrupt** to stop a reply and **Talk** to correct it.

If you opt into **Hands-free** before starting, the microphone opens on Start and after each spoken reply. Pause briefly to send. **Mute** or switching away stops capture and playback and cancels the current turn. After unmuting or an error, choose **Talk** to resume. **End call** or Escape clears the temporary transcript. Naadan keeps a short conversation in memory for follow-ups. It does not save recordings, add calls to history, read approved memories, place phone calls or run tools from speech.

Call needs the selected local Chat model running in Ollama, a default Windows microphone supporting 16 kHz mono PCM, microphone permission for desktop apps, the English (United States) desktop Speech pack with Microsoft Speech Recognizer 8.0 (SAPI), and an English Microsoft desktop voice such as David or Zira. This preview recognizes US English only. It has no Malayalam dictation, online fallback or automatic downloads.

This repository contains the desktop and Android source, tests, bundled offline UI assets and build scripts. Installers, model weights, chats, saved projects, backups, credentials and private signing keys stay outside Git. The checked-in desktop release key is a **public verification key**, not a signing secret.

After setting up the development environment, run the source checkout with the separate Preview profile on Windows.

```powershell
.venv\Scripts\python.exe -I -B scripts\preview_entry.py
```

Desktop releases carry a project Ed25519 signature over the ZIP's manifest. The installed app verifies that signature and checks every payload file before activating an update. The Windows executable and Setup use **no Windows Authenticode signature**. When opening a downloaded Setup for the first time, SmartScreen may show **“Windows protected your PC”** and identify the publisher as unknown. Device policy or Smart App Control can block execution. For an initial installation, obtain Setup from the project release and compare its SHA-256 with the release evidence. The ZIP signature alone cannot authenticate the separate Setup executable. [Release and verification guide](docs/RELEASING.md) · [Microsoft's SmartScreen guidance](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)

The [daily-use guide](docs/DAILY-RELIABILITY.md) covers drafts, task recovery, backups, trusted phone reconnection, saved connections and verified updates. The [teaching guide](docs/TEACHING-STYLE.md) describes the shared laptop/phone explanation styles. Active chat data is stored in the current user's local app-data folder; the original source-folder database is retained after migration. Optional image, browser and website-validation toolchains remain separate from the bundled Chat/Work runtime.

To contribute a fix, set up a development profile and run the checks for the affected component. [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Report a vulnerability](SECURITY.md)

## Assistants on Windows

In Preview, open **Dot** in the sidebar. The first time, enter a name or choose **Skip** to keep Dot. Use **Rename** later to change the sidebar, heading and assistant reply labels. The name stays in this profile and is separate from approved memory. On the installed 1.5.0 release, this page is called **Assistants**.

This conversation uses the local model selected in Chat. The two example buttons fill an empty draft. Press **Send** or Enter to submit. Use **Memory** on this page to add, edit or forget notes. Recent notes help with replies as context space allows. The model cannot save notes or run actions.

Try “Remind me in 10 minutes to stretch” or “Remind me every Monday at 9am to plan my week”. English reminder commands work even when the model is offline. For precise dates, time zones and repeats, select **+ Reminder**. Schedules use the PC’s detected zone by default and keep the selected zone when you travel. **Edit** and **Cancel** appear on a card only after a successful save. Generated text alone never schedules anything.

**Activity** shows upcoming, delivered and missed reminders. Keep the PC awake and naadan.ai running for on-time delivery. The app can run in the tray. It cannot wake a sleeping or powered-off PC. Windows may suppress pop-ups, so the saved Activity record is the reliable place to check. After a delay of more than a minute, Activity marks the reminder missed. Missed repeats are grouped into one entry and the schedule continues at the next future occurrence. Calendar repeats skip a nonexistent local time and run only once during a repeated hour.

The Assistants conversation, draft, notes, schedules and Activity stay in the local database. SQLite backups include them. Restoring an older backup also rolls back delivery history and may reactivate a reminder. Ordinary Chat exports and phone chat history exclude Assistants.

## Sites

Open **Sites** on the laptop, or choose **Sites** from the phone menu. Describe a website or a small browser tool, then create it and request changes within the same project. Saved versions have a preview, check results, ZIP export and reversible version restore. Creation, revisions and Chat/Work share one task slot. Existing chats remain separate.

Sites builds local HTML, CSS and JavaScript with the downloaded models. Checked versions must pass the real local file, code and browser checks, including desktop and phone layouts. A failed or stopped build keeps its request and draft files without replacing the last checked version. The phone uses the paired laptop for generation; its visual preview disables JavaScript, so interactive testing happens on the laptop. Public hosting, domains, accounts, databases and payment processing are separate capabilities and are not supplied by this local builder. ZIP export includes only the three website files.

The generated asset inventory is limited to `index.html`, `style.css` and `app.js`. Missing photos, resumes and contact details must be clearly labelled placeholders, and unavailable downloads or contact submissions must not be presented as working features. Failed checks explain the missing file or check category; detailed checks remain available in **History & details**.

Website validation requires the optional Node.js and Python/browser tools. Missing tools produce a retained-draft failure with setup guidance. [Sites API contract](docs/SITES-API.md)

If Ollama is already running, its environment cannot be changed by the app. Set `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_NO_CLOUD=1` in the server's environment and restart it to enforce those limits at the server too. Within naadan.ai, a shared GPU lease serializes all model requests, unloads other Ollama models before switching, and verifies Ollama releases the GPU before starting image inference. Other programs using the GPU are outside this application's control.

## Set up a Windows source checkout

Install official Python **3.12**, Git, Ollama and Node.js (the tested Node version is in `.node-version`). Use an NVMe drive for the app and active weights. Do not use PyInstaller with Torch.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1 -DownloadAssets
powershell -ExecutionPolicy Bypass -File scripts/create-shortcut.ps1
```

The core lockfile records the resolved package versions. `package-lock.json` pins the diagram, font, icon and web-check packages. `setup.ps1` uses the Python lockfile; npm tooling and Chromium require the explicit `-DownloadAssets` option. Runtime assets are bundled under `local_foundry/assets/vendor`. Inter and JetBrains Mono are bundled with their SIL Open Font License notices. See `THIRD_PARTY_NOTICES.md`.

### Explicit, one-time model downloads

Model names were checked against the official catalogues; references are in `docs/SOURCES.md`. These commands deliberately use the internet. The app itself has no automatic pull path.

```powershell
.venv\Scripts\python.exe scripts/download_models.py --download --url http://127.0.0.1:11434 --models qwen3.5:4b qwen2.5-coder:7b qwen3.5:9b gemma4:e4b
powershell -ExecutionPolicy Bypass -File scripts/setup-images.ps1
```

Change `--url` to match your local Ollama service. SD-Turbo is the default image model. The two experimental image profiles require separate downloads and hardware validation.

```powershell
.venv\Scripts\python.exe scripts/download_models.py --download --image flux-klein-4bit
.venv\Scripts\python.exe scripts/download_models.py --download --image z-image-turbo
```

FLUX uses on-load NF4 quantization of its transformer and text encoder with CPU offload. Z-Image uses sequential CPU offload. Either can exhaust available system memory while loading; errors are reported, and the worker process exits to release memory. SD-Turbo uses 512 × 512, one step and guidance 0. Image inference runs in a separate killable Windows Job Object and uses local-only weights. Its process exits after every request, releasing Torch and CUDA allocations.

### Benchmarking local models

Download the candidates first. Then turn off Wi-Fi, unplug Ethernet and run:

```powershell
.venv\Scripts\python.exe -m local_foundry.benchmark --url http://127.0.0.1:11434
```

It checks interface state without contacting internet probes, refuses an online run, and never downloads weights. For every installed candidate it measures cold load, decode tokens/s, sampled peak total GPU memory (NVML), app/system/Ollama RAM, context residency, 20 tool requests and 10 tiny arithmetic coding tasks. All model answers and per-case outcomes are retained in JSON; coding expressions run through a bounded AST allowlist, not unrestricted generated code.

The context sweep is 2048/4096/8192/16384/32768. `max_tested_gpu_context` is the largest tested allocation reported fully resident by Ollama, **not an exhaustive theoretical maximum or a long-document quality score**. Each context entry records requested/actual context and CPU/GPU residency. NVML peak is total device usage, including other apps. RAM readings distinguish app RSS, summed Ollama process RSS and total system usage; shared memory can be double-counted in summed RSS. Sampling is 100 ms, so brief spikes may be missed. The coding set is a deliberately tiny sanity check, not a general programming benchmark.

A new benchmark writes its results locally. A model needs at least 90% tool success, 80% coding success and a fully GPU-resident tested context to qualify. A passing offline run recommends a primary and writes `ollama-version.lock`. The launcher checks the pinned server version when a pin exists. Optional specialist and fallback models remain explicit choices in Settings.

A backend crash stops that candidate and leaves unfinished cases unmeasured. Review the raw outcomes alongside timing and memory use before choosing a model.

Check available disk space before downloading large image weights. The download helpers reserve 4 GiB of free space. Inference performance and memory fit require a run on the intended hardware.

If full-file downloads stall, `scripts/fetch_torch.py --download` and `scripts/fetch_sd_turbo.py --download` provide publisher-hash-verified resumable transfers. They are explicit network utilities, not runtime dependencies. CUDA Torch was installed from the official verified wheel and the compatible image dependency versions are pinned in `pyproject.toml`, `constraints-images.txt` and `requirements-images.lock`.

## Use the workspace

The Android companion connects to the laptop's local model through paired HTTPS and provides two native home-screen widgets. Choose a release with a signed APK, then follow the pairing guide. [Releases](../../releases) · [Android installation, pairing and widgets](mobile/README.md)

The interface combines a compact workspace sidebar with a spacious chat view. Conversation search and history stay in the sidebar. The sidebar switches between Chat and Work. The compact composer grows as you type; Options contains model, approved-memory and project controls. Citrus Noir uses charcoal, clean white type and lime accents across the desktop, including Assistants. Light mode uses ivory surfaces and a deep olive accent. Both respect your custom accent from Settings. Task progress appears in the header, and the desktop pet has been removed. Press Ctrl+N for a new chat or Ctrl+K to search conversations.

Chat's **Answer style** control edits this chat's approach, length, familiarity, examples and diagrams. A broad learning request can ask once how to frame the answer. Choose a suggested style or type a preference, then press **Send** to answer the original question; **Skip** prepares a default-style continuation. Sending a different question ignores the offer and answers that new question without repeating the framing request. Explicit instructions and feedback such as “too long” take priority. **Use for new chats** is an explicit default-setting choice; existing chats retain their own saved profile, separate from approved personal memory.

- **Chat:** choose a downloaded local model. Streaming is throttled for lightweight rendering. Enter sends, Shift+Enter inserts a newline. History persists in SQLite and can be searched with FTS5. Code blocks have copy buttons. Stop preserves partial text and marks it stopped. Concept explanations can include local native flow diagrams inside the answer: rounded boxes, arrows and outcome notes. Desktop diagrams switch between horizontal and vertical layouts to fit the available width; Android stacks the steps vertically. Long diagrams provide **Expand** and **Collapse** controls while full-message copy preserves their source. **Show visually** prepares a follow-up draft without sending it or replacing an existing draft. See the [teaching guide](docs/TEACHING-STYLE.md) for examples and accuracy limits.
- **Work:** switch from Chat to Work to create a plan, draft each step and save the result under `projects/work/`. The current step and expandable step list reflect actual model calls and file saves, with completed, failed and stopped states. Drafting is labelled as generation. **Open result** is enabled by recorded completion and a saved result, rather than a model's claim that an action occurred. Desktop opens the saved file; the phone can view/copy the delivered result text. Project tools and Build portfolio remain available through Project workspace for their controlled actions. Delete chat uses confirmation and removes both messages and search entries; saved project files remain separate.
- **Project tools:** the model returns schema-validated JSON proposals. Python dispatches only registered tools. Malformed proposals get two repair retries, then fail. Tool results are marked untrusted and appear as collapsible cards. Arbitrary shell commands are not exposed.
- **Build portfolio:** choose a new, empty subfolder of `projects/`, write the request and select Build portfolio. The primary model creates a spec and browser acceptance checks; the coder creates static HTML/CSS/JS. The app runs static link rules, `node --check`, TypeScript `checkJs`, HTML-Validate, Stylelint and real Chromium checks. Each failing result feeds back to the coder, with an initial attempt plus four repair rounds. Only a passing generated state is committed. The workspace shows files, spec, checks, logs, a commit summary, and a real browser screenshot with a local preview link.
- **Preview:** binds to `127.0.0.1` on an ephemeral port. Hidden paths, directory listings and escapes are refused. A content security policy blocks external connections and executable inline content. Playwright aborts external requests and reports console errors, page errors, bad HTTP responses and broken links.
- **Plugins:** connect GitHub, Notion, Slack, Linear, Todoist or Supabase from the sidebar. Verify the connection, load supported data, then choose **Add to chat** to append it to a local draft. Credentials stay in memory unless you opt in to Windows-account-protected storage. Use **Reconnect saved account** to verify a saved connection after restarting; providers are not contacted at startup. See `docs/PLUGINS.md` for setup and supported operations.
- **Memory:** view every approved item, approve additions, approve edits and confirm deletions. Memory is included in chat only when the checkbox is selected. Chat cannot silently save facts.
- **Explain visually:** the separate advanced editor asks the local model for Mermaid, a restricted JSON chart or KaTeX. Ordinary Chat's native flow diagrams do not require opening this editor. The embedded web view is created lazily, uses bundled libraries, blocks network requests and exposes no Python tool bridge. Syntax errors go back for at most three repairs, then source and text remain visible. Export PNG, or SVG (native vector for Mermaid; a PNG inside an SVG container for chart/math).
- **Recipes:** save ordered local chat/portfolio/image steps. Stop or failure aborts the remaining steps. APScheduler restores interval schedules from SQLite while the app is running, including in the tray. By default a due recipe notifies; checking “Authorize automatic local execution” authorizes scheduled execution. Busy schedules are logged and skipped, not queued indefinitely. Scheduled portfolio steps always use new folders. Explicit **Quit** stops the scheduler.
- **Settings:** everyday controls cover appearance, answer preferences, connected apps, phone access, backups and tray/startup behavior. **Advanced settings** contains runtime addresses, coding model/context controls, optional tool runtimes, verified updates and one-time API requests. One token file drives dark/light themes and the accent color. The model selector can display uninstalled candidates, but requests fail with a clear download requirement. Cloud-backed models are refused.

## Security boundaries

All model-facing file and Git paths are limited to `projects/`. Path traversal, junctions, symlinks, protected metadata, NTFS alternate streams and reserved Windows filenames are rejected. Writes to existing files and deletions require a one-use UI-issued capability bound to the exact action and payload. File/web/tool content is data and never recursively parsed for dispatch. Model-origin protocol validation does not make prompt injection impossible; policy and capabilities limit its effects.

Only predefined subprocess argument arrays execute, never a shell string. On Windows processes start suspended, enter a kill-on-close Job Object, then resume, so Stop terminates the whole descendant tree. Timeouts also kill descendants. Git remote/network commands, hooks, executable helpers, unsafe attributes/configs and arbitrary commit filters are excluded from managed projects. The workflow initially requires an empty destination and owns its generated files for bounded repairs; it refuses existing user projects rather than overwriting them.

The UI Automation wrapper is read-only and returns text from a PID whose executable is inside an allowlisted folder; it does not expose unrestricted desktop clicks. The folder policy is an application boundary, not an OS sandbox against a malicious local administrator or concurrent filesystem reparse-point races. Do not allow another program to modify an active project directory while tools run.

### Optional internet integrations

Windows stores active app data and new projects under `%LOCALAPPDATA%\naadan.ai` by default. Moving a checkout into a synced directory can expose files saved in it to the sync provider. Use local, unsynced directories for private projects, evidence and model weights. Migration retains the original source-folder data.

The **Plugins** page provides six built-in app connectors. Every connection starts disconnected. Connect, reconnect and load buttons initiate bounded reads; there is no startup or background provider polling. Tokens stay in memory by default. After verification, the optional **Remember this connection securely on this Windows account** choice saves credentials with Windows DPAPI protection under the app's local data folder. **Reconnect saved account** re-verifies them; **Disconnect** also removes the saved credentials. Redirects are refused, and a visible online indicator appears during each request. Retrieved data enters a chat draft only through **Add to chat**. The connectors do not send chat or memory to the providers and do not expose write actions. Real account access requires your provider token and permissions.

Settings also retains **Advanced API requests** for one-time GitHub `/repos/` or Supabase `/rest/v1/` reads. These require enabling the provider and confirming the exact HTTPS GET URL. Supabase uses a publishable key and optional authenticated user token; existing tables need appropriate grants and RLS policies. The app neither creates a hosted schema nor accepts service-role keys. A cloud LLM fallback is absent, so connected-app data is still discussed using your local model.

## Developing on non-Windows

Linux and macOS contributors can work on the Python modules for answer preferences, lesson visuals and release verification using Python 3.12. The contributor guide includes a headless test command. Windows runs the complete desktop regression suite. DPAPI storage, native process containment, Windows UI Automation, installer activation and firewall repair need Windows. A successful portable test run establishes the tested logic only. [Development instructions](CONTRIBUTING.md) · [CI configuration](.github/workflows/ci.yml)

## Checks and hardware acceptance

The [desktop architecture](docs/ARCHITECTURE.md) separates owned page widgets,
display-free controllers and Qt adapters behind the compatible `Window` entry.
The architecture gate enforces production size and exception-handling limits.

Phone credential rotation, certificate expiry warnings and renewal steps are in
[Phone bridge maintenance](docs/PHONE-BRIDGE.md). The [threat model](docs/THREAT-MODEL.md)
documents the enforced boundaries, abuse limits and remaining risks.

Android screen ownership, SDK/signing decisions and isolated device checks are in
[Android quality](docs/ANDROID-QUALITY.md). See the
[Phase 4 results](docs/PHASE4-RESULTS.md) for checks actually run and remaining limits.

For the pinned development environment, CI matrix, coverage floor and secret
checks, follow [Quality gates](docs/QUALITY.md). Keep the optional image backend
in its existing environment; the quality environment uses a newer build tool.

```powershell
python scripts/check.py
# With Wi-Fi/Ethernet disabled:
.venv\Scripts\python.exe scripts/verify_runtime.py --url http://127.0.0.1:11434 --portfolio --image sd-turbo
```

`--diagnostic` explicitly permits an online hardware diagnostic and labels it non-offline; it can never pin an Ollama version. Use `--benchmark` for the complete candidate matrix. Raw reports include real output, timing, residency, failures and memory. The test suite separates fixture-model workflow tests from actual model runs. Chromium tests are real browser executions. The Stop test starts a real parent/child process pair and verifies both terminate; the Qt test also clicks the Stop button on a cancellable stream.

Keep cold and warm timings separate and close other GPU apps before comparing models. Re-run acceptance after updating Ollama, CUDA/Torch or model weights. Archive old outputs, SQLite backups and extra model copies to the optional external HDD; keep active models on NVMe. No automatic archive deletion or disk moves are performed.

Visual explanations retain their source in conversation history. The Workspace's local diagram editor can render pasted/saved source without starting a model. Long chat responses use the outer conversation scrollbar rather than clipping the message. Browser error collection is bounded, and controlled subprocess output reports whether it was truncated.

## Repository layout

`local_foundry/` contains the app, policy, storage, workflow, benchmark, renderer and workers. `templates/portfolio/` is a checked static starter with clearly marked placeholder content. `scripts/` contains setup, explicit downloads, launcher and real-machine verification. `tests/` covers policies, storage, retries, cancellation, workflow, native UI and web rendering. `artifacts/VERIFICATION.md` summarizes checks and points to the evidence archive. `data/`, `projects/`, `models/` and the virtual environment are local-only and ignored by Git.
