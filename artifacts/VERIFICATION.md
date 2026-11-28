# Local Foundry — verification and handoff

The desktop implementation is built and the core runtime checks below passed on this laptop. **This is not a fully offline-certified release:** Wi-Fi remained active, no passing Ollama version pin was created, and the experimental upgrades and live integrations have limits listed below. No unmeasured model result is represented as passing.

## Start the app

Double-click **Local Foundry** on the Windows desktop, or run `C:\Users\vasud\OneDrive\Desktop\CFV\launch.bat`.

The Python 3.12.10 virtual environment, local web assets, Chromium, CUDA Torch, SD-Turbo and all four requested Ollama candidates were downloaded. The launcher was actually run in check-only mode and detected Ollama **0.32.14** at **127.0.0.1:11435**. The desktop shortcut was created at `C:\Users\vasud\OneDrive\Desktop\Local Foundry.lnk`.

Setup instructions and limitations are in `README.md`; feature-to-source mapping is in `docs/REQUIREMENTS.md`. The live native screenshot is `artifacts/screenshots/desktop-live.png`. The app uses a venv and launcher, not PyInstaller.

## Automated checks

`scripts/check.py` completed with all ten recorded check groups returning exit code 0:

| Check | Actual result |
| --- | --- |
| Ruff | All checks passed |
| mypy | No issues in 25 source files |
| Phase 0 benchmark fixtures and policy | 8 passed |
| Phases 1/3 native UI, history, memory controls, Stop, pets and scheduled recipes | 9 passed |
| Phase 2 portfolio workflow with real linters, Git and Chromium | 3 passed |
| Phase 4 storage, capabilities, process trees, providers and boundaries | 18 passed |
| Model tool protocol and verified readback | 1 passed |
| Registry browser/subprocess tools and escaped dependency guard | 2 passed |
| Mermaid, Chart.js, KaTeX and renderer error handling in real Chromium | 2 passed |
| Actual embedded Qt web view | 1 passed |
| **Total pytest cases** | **44 passed** |

The unedited command output is in `artifacts/checks.txt`. `pip check` also reported **No broken requirements found**. The final launcher check and `git diff --check` passed. Tests using a model fixture are distinguished from actual inference below; they are not claimed as model benchmarks.

## Phase 0 — model benchmark

These are **online diagnostics through local Ollama**, not a Wi-Fi-off benchmark. The offline-only command correctly refused the active Wi-Fi interface and saved the refusal in `artifacts/benchmark/benchmark.json`.

| Model | Model load, seconds | Decode tokens/s | Peak total GPU MiB | Largest tested fully GPU context | Tool requests | Tiny coding cases |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| qwen3.5:4b | 6.69 | 65.75 | 4,895 | 32,768 | 20/20 | 10/10 |
| qwen3.5:9b | 10.10 | 40.82 | 6,561 | 4,096 | 20/20 | 10/10 |
| qwen2.5-coder:7b | 5.98 | 50.39 | 6,293 | 16,384 | 20/20 | 10/10 |
| gemma4:e4b | Failed during context sweep | Not a usable completed result | Unavailable | Unreliable partial result | Not completed | Not completed |

Qwen 9B partially offloaded at the tested 8K context. Qwen Coder partially offloaded at 32K. Qwen 4B remained fully resident through the sweep's 32K ceiling; this does not establish its theoretical maximum context. GPU residency is Ollama's report, and NVML peak is total device use, including other programs. Model-load timings follow an explicit unload, but operating-system file caches were not purged.

Gemma produced an initial response, then Ollama returned HTTP 500 with a native `llama-server`/CUDA context initialization crash. Its reported 255 MB residency appeared incomplete for this model, so the partial context/speed figures must not be used to certify it. It is excluded from the suggested setup.

**Provisional lineup:** Qwen 3.5 4B as the default with a conservative 4K context; Qwen 9B as an optional 4K alternative; Qwen Coder 7B as the optional coding specialist. This recommendation remains provisional until the offline acceptance passes. No version lock was manufactured.

The 10 coding tasks are bounded arithmetic expression checks, not a general software engineering benchmark. The original checker incorrectly rejected bounded squares and ordinary code fences. Stored raw answers were re-evaluated after correcting those two checker limitations; original results are preserved in `benchmark-original-checker.json`. No timings were regenerated or invented during rescoring.

Full raw answers, contexts and metrics: `artifacts/diagnostic-benchmark/benchmark.json` and `benchmark.csv`. Gemma's crash details: `artifacts/gemma-diagnostic/benchmark.json`. Early per-Ollama RSS values omitted runners named `llama-server`; current telemetry includes them. Treat early Ollama RSS as incomplete; system RAM and NVML values are preserved as measured.

## Phase 1 — real local chat and switching

Qwen 4B produced actual streamed text, and SQLite conversation/history, model selection, GPU/RAM display, unload and partial-response persistence passed native Qt tests. The initial cold diagnostic measured 58.12 tokens/s and 20.87 seconds model load; later page-cached diagnostics differed, as recorded in their raw reports.

The real startup screenshot showed approximately **124 MiB app RSS** with no Torch image worker in the GUI process. This is an observed idle snapshot, not a maximum RAM claim. The machine has approximately 16 GB physical RAM and an RTX 4060 Laptop GPU with 8 GB nominal VRAM.

## Phase 2 — real portfolio workflow

The actual Qwen 4B → Qwen Coder workflow generated a portfolio in **49.02 seconds**, with the initial attempt plus **one repair**. Real TypeScript errors about nullable DOM elements were returned to the model and repaired.

The resulting HTML/CSS/JS passed static links/anchors, JavaScript syntax and types, HTML-Validate, Stylelint, and Chromium interaction/console/link checks. A subsequent final recheck also passed the new source guard and all other checks. Source guards prevent compiler imports/references from leaving the project and reject checker-suppression directives.

Only the passing code was committed in the generated project's Git repository, commit `d3ba72e8433f661ff14d06ac20f2afe307cce0f0`.

Output folder: `projects/verified-portfolio-1795884538082964100`.

Evidence: `artifacts/portfolio-acceptance-diagnostic.json`, `artifacts/portfolio-recheck.json`, and the project's `preview.png`. Diagnostic preview servers are closed after checks; historical localhost URLs in JSON are not live links. The app keeps its own current preview alive while open.

Earlier failed planning, sampler-schema and code-generation runs remain in the other portfolio diagnostic JSON files. They were not relabeled as successful. Fixture workflow tests separately establish the four-repair cap and that a failing generated state is not committed.

## Phase 3 — events, workspace, pets and Stop

The workspace shows actual files, a full committed diff, preview screenshot/URL, specification, checks, errors and logs. Moss uses an original, clearly marked placeholder SVG sprite sheet. State changes come from real task events, and clicking it opens the same chat/model selection.

The actual model tool agent requested a write, Python executed it and verified the readback, the model requested a read, and only then returned the real contents. Evidence: `artifacts/agent-smoke.json`.

For a real Qwen stream, client cancellation took **0.0005844 seconds** in the recorded high-resolution sample. This measures the local stream/thread stop, not a guarantee about every tool or server cancellation. The raw socket-close error is retained as expected cancellation evidence. A subsequent explicit unload returned an empty `/api/ps`. Evidence: `artifacts/stop-diagnostic.json`.

The Qt Stop button was also clicked in a cancellable-stream test, and a real Windows parent/child process pair was terminated using the Job Object. Timeouts also killed their process trees. No claim is made that arbitrary external provider calls always stop within the local-stream timing.

## Phase 4 — real image, memory, scheduling and launcher

SD-Turbo generated a real **512 × 512 PNG** through the validated image tool after an active Qwen model was unloaded:

| Measurement | Actual value |
| --- | ---: |
| End-to-end cold image request | 63.92 s |
| Worker pipeline load/generation portion | 21.14 s |
| Torch peak allocated VRAM | 3,097.6 MiB |
| Peak total device VRAM | 3,834.6 MiB |
| Image worker peak RSS | 1,640.3 MiB |
| Total device VRAM after worker exit | 232 MiB, matching baseline |
| Loaded language models after image | None |

The system RAM peak included other laptop programs and reached approximately 15,655 MiB of 16,092 MiB available physical RAM. This is not the image worker's RAM footprint. The GUI does not retain Torch or the image model after the worker exits.

Output: `projects/images/verified-sd-turbo-1795889510156750000.png`.

Evidence: `artifacts/image-diagnostic.json`. All three SD weight files were checked against publisher SHA256 values; the publisher revision and file metadata are in `models/sd-turbo/download-manifest.json`. Torch 2.11.0+cu128 was also checked against the official wheel-index SHA256 and executed a real CUDA tensor operation on this RTX 4060.

Real SQLite memory add/view/delete passed. The Memory screen's add, edit, declined delete and approved delete paths passed tests. Saved recipes persist and an actual APScheduler event reached Qt and ran two ordered local steps with a model-stream fixture. A scheduled recipe does not overwrite an unsent chat draft. Scheduling requires the app to remain open.

## Remaining unverified behavior and practical limits

- **Physical Wi-Fi-off acceptance and Ollama pin:** not completed. Wi-Fi was active; this execution session was not an administrator. Turn off Wi-Fi/Ethernet and run the README's offline benchmark and final acceptance commands. Until then, this is not an offline-certified build.
- **Gemma 4:** native Ollama/CUDA crash, as recorded. It is downloaded but is not recommended on this tested server version.
- **Experimental image inference:** FLUX NF4 and Z-Image profiles/classes exist, but inference was not benchmarked. Publisher component weights total approximately **48.8 GB** against **33.2 GB** free in the workspace at preflight; Z-Image alone needs about **32.8 GB** before reserve/configuration files. No existing weights were removed to make space. Metadata-only evidence is `artifacts/upgrade-preflight.json`; it is not an inference result.
- **Live GitHub/Supabase:** off by default and not contacted with user credentials. The scoped confirmation/host/GET/indicator logic was tested using a mock HTTP transport. Supabase accepts publishable keys, not service-role keys; this app does not create or change hosted schemas/RLS.
- **Successful Windows UI tree traversal:** implementation is read-only and restricted to project executables. The out-of-allowlist denial was tested; no representative user project executable was supplied for a successful live traversal.
- **Export format:** Mermaid SVG is vector. Chart/math SVG exports wrap a PNG. The native save-dialog export workflow was not separately automated.
- **Allowlist/storage assumption:** project tools use `projects/`; portfolio generation requires an empty new folder. The folder policy is an application boundary, not an OS sandbox against malicious local administrators or simultaneous filesystem manipulation. This checkout is under OneDrive; OS synchronization is outside app control. Use an unsynced checkout for device-only storage.
- **Internet/model behavior:** core requests use loopback Ollama and local-only image assets. Cloud model fallback is not implemented. An existing Ollama service must be restarted with the documented environment variables to enforce its server-wide one-model setting; the app itself serializes GPU access and unloads between model types.

The raw reports and the checks above establish the tested behavior. They do not establish global packet-level offline operation while Wi-Fi is active, general coding quality from ten tiny tasks, or suitability of unbenchmarked experimental models.
