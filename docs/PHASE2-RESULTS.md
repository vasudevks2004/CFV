# Phase 2: desktop decomposition

This update stays on the local `codex/phase2-window-architecture` branch. It has
not been pushed, published, installed or packaged into a new desktop/Android
release. The existing backend and application data are preserved.

## Changes

- Committed 16 passing Window characterization tests before production extraction
  (`a4fdac3`). They cover navigation, drafts, history, preferences, Work, phone
  access, saved results, task admission and close behavior.
- Replaced the large Window implementation with a 113-line compatibility entry
  and a 125-line MainWindow shell. Owned widgets emit named intents; small Qt
  adapters connect them to display-free controllers and existing services.
- Preserved shared Chat/Work navigation and the existing phone dialog. Sites and
  Plugins retain their public widgets with smaller presentation helpers.
- Kept worker callbacks on the GUI thread using concrete QObject receivers and
  released completed job relays. Added regression cases for repeated jobs,
  scheduler replacement, close failures and application startup failures.
- Split remaining oversized production modules so the size rules apply to the
  entire application, with no legacy size exemptions. The 157 production modules
  have maxima of 323 lines per module, 269 per class and 50 per function.
- Replaced broad inner catches and silent suppression with specific exceptions.
  Reviewed UI, request and worker boundaries log fixed event codes and bounded
  exception type names, then surface safe messages. Unexpected exception values,
  tracebacks, credentials and chat contents are not logged.
- Preserved cancellation callback order and attempted all cleanup callbacks,
  including after a callback fails. Added process-ordering, failure-sanitization
  and cancellation regression tests.
- Added an architecture gate to local checks, pre-commit and both Python CI jobs.
  It checks size, exception boundaries and direct/transitive Qt imports from
  controllers. Adversarial tests exercise the gate itself.
- Added golden checks for theme output, preference prompts and plugin requests.
  Raised the measured Windows coverage floor from 81.04% to 85.70%.

## Complete Windows checks

The final complete five-gate run passed: **852 tests passed, 1 skipped, 0 failed,
0 errors** in 473.42 seconds. Coverage was **85.81% (10,549/12,294 statements)**,
above the raised **85.70%** floor. Ruff had zero violations, all 257 Python files
were formatted, architecture passed and strict mypy checked 158 source files
without issues.

The preceding complete run also passed with the same test counts and **85.73%**
coverage. The floor retains that lower measured run to 0.1% precision rather than
assuming asynchronous branches will produce identical coverage every time.

The skip is an existing symbolic-link fixture unavailable to this Windows
account. Offscreen Qt tests exercised desktop behavior; they are not a manual
review of the installed application.

Evidence remains local under ignored `.runtime/`: the first run is
`phase2-first-complete-gates.log` and `phase2-first-test-results.xml`; the final
run uses `phase2-complete-gates.log`, `test-results.xml`, `coverage.xml` and
`htmlcov/`.

## Additional checks

- All six repository hooks passed: Ruff, Ruff format, strict mypy, architecture,
  YAML validation and offline secret detection. The scanner's eight new findings
  were reviewed public stylesheet checksum fixtures, not credentials. All 39
  previously reviewed baseline entries remain unchanged; no new scan exclusion
  was added. `git diff --cached --check` also passed.
- Android checks completed offline with a forced task rerun: **16 unit tests
  passed, 0 failed, 0 errors, 0 skipped**. Debug and release lint each reported
  **0 issues**; all 55 Gradle tasks executed successfully. Evidence:
  `.runtime/phase2-android.log` and `phase2-android-evidence.json`.
- Android used the complete installed JDK 24.0.1. Android Studio's bundled Java
  could not start because its `jvm.cfg` was missing; the fallback required no
  source/configuration change. Existing javac deprecation notes remain; Gradle
  ran with `--warning-mode=fail` and both lint reports contain no warnings/errors.
  CI's JDK 21 run remains unverified locally.
- Coverage-floor comparison against the Phase 1 commit `db66ce6` passed.
- Actionlint passed all three workflows; pre-commit configuration validation
  passed. The existing Python environment reports no broken requirements.
- Independent read-only runtime/security review found no demonstrated regression
  in the reviewed startup, GUI delivery, close/restart, cancellation, pairing,
  authentication, certificate binding or signed-update paths.
- The release verification key, backend/configuration/security modules,
  dependency lock and mobile source are unchanged from Phase 1. No private data,
  model, project, recovery or signing files were staged.

## Remaining verification and risk

Hosted Windows/Linux CI and CodeQL have not run because this update remains
local. There was no physical-phone test, new signed Android build, installed
desktop smoke test or real-model/GPU quality evaluation in this phase. Automated
tests and source review reduce regression risk; they do not prove every
interactive behavior or model answer is correct.

The optional image environment and its previously documented dependency risks
remain unchanged. This refactor does not claim to resolve them. See
[QUALITY.md](QUALITY.md) and [ARCHITECTURE.md](ARCHITECTURE.md) for repeatable gates
and the resulting structure.
