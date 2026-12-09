# Phase 3: phone bridge hardening

Changes are local on `codex/phase3-phone-hardening`, based on Phase 2 `c9499ba`.
No push, publication, installation, signing-key replacement or real-profile
credential/certificate maintenance was performed.

## Implementation

- Added a closed-schema JSON audit log at `<profile>/logs/phone-bridge.jsonl`.
  It rotates at 256 KiB with three backups and records only fixed event types,
  numeric statuses and bounded counts. Source addresses, headers, credentials,
  bodies, chat contents, exception values and tracebacks are excluded.
- Added source-IP request and pre-TLS attempt buckets (60/second, burst 120),
  escalating failed-authentication lockout after five failures (1 to 300 seconds),
  and bounded source tracking (1,024 entries; 600-second idle expiry). Connection
  budgets allow eight total and four unauthenticated connections, including TLS
  handshakes, shared across listeners during Wi-Fi rebinding.
- Authentication occurs before body reads. Credential generations are checked
  again before routing, preventing a request already reading its body during
  rotation from admitting work under a revoked credential. Duplicate framing and
  ambiguous JSON inputs are rejected; malformed request errors do not reflect
  hostile request lines.
- Added desktop credential rotation that preserves the exact certificate/key,
  explicit paused certificate renewal, and initial/hourly expiry warnings at
  30 days. Protected identity persistence is atomic; expired identities can be
  renewed explicitly without bypassing certificate validity checks.
- Moved slow saved-file reads/ZIP exports outside the bridge state lock while
  retaining serialized admission and mutation checks. HTTP/1.0 and one request
  per connection remain; the keep-alive decision is documented.
- Android honors bounded Retry-After delays, handles credential/pin failures with
  clear recovery messages and validates a bounded canonical path grammar. Same-pin
  refresh preserves state; changed pins require explicit trust confirmation and
  unsent work blocks replacement. Pending POSTs are never automatically replayed
  because a new code was pasted.
- Added bounded Hypothesis tests for request parsing, FolderPolicy and signed
  release manifests/paths, plus deterministic generated Android path/header
  tests. A demonstrated superscript reserved-device-name bypass in FolderPolicy
  was fixed by enforcing its existing Windows device-name prohibition.
- Added [the threat model](THREAT-MODEL.md) and
  [maintenance/migration instructions](PHONE-BRIDGE.md). Hypothesis is a pinned
  development dependency; no new app-runtime network access was added.

## Windows verification

The complete five-gate run passed: **934 tests passed, 1 skipped, 0 failures,
0 errors** in 162.47 seconds. Coverage was **86.43% (11,044/12,778 statements)**.
The floor is raised from **85.70% to 86.30%**, leaving a small margin for coverage
of asynchronous branches. The measured full-run data also passes the raised
floor; coverage-floor comparison against Phase 2 prevents a reduction.
The preceding complete run also passed with the same test counts and coverage.

Ruff had zero violations; all **273 Python files** were formatted; architecture
passed and strict mypy checked **165 source files** without issues. All six
repository hooks passed, including offline secret detection, with no baseline
changes or added scanner exclusions. The existing symbolic-link fixture was
skipped because this Windows account cannot create it.

The full run includes the new pre-TLS/malformed-request cases, real loopback TLS
lockout/concurrency/rotation checks, all 25 path/release property tests and 12
parser checks. Identity/desktop maintenance checks also passed separately (48 tests).
Existing Python and Android security tests were retained without edits.

## Android verification

All **30 JVM tests passed**, with **0 failures, errors or skips**, retaining the
original 16 tests. Debug and release lint each reported **0 issues**. Gradle ran
offline with all 55 tasks executed, `--rerun-tasks --warning-mode=fail`, using the
complete installed JDK 24.0.1. The existing javac deprecation notes remain. CI's
JDK 21 run remains separate and unverified locally.

Seeded property/mutation checks cover more than 28,000 path cases and 4,000
arbitrary Retry-After headers. Mocked connection tests verify 401/429 recovery
without error-body reads and prevent immediate reconnect attempts during lockout.
These checks do not replace a real Android TLS handshake or physical-phone test.

## Security review and supporting checks

- Independent review found no open demonstrated regression after verifying shared
  reconnect budgets, disconnected-response logging, credential generations,
  protected persistence and Android trust boundaries. Its final selection passed
  27 transport/identity tests. Audited source hashes are retained locally.
- The Python lock audit found **0 known vulnerabilities across 87 dependencies**,
  with no skipped dependencies. The audit ran in the separate quality environment;
  it does not audit or repair the optional image environment.
- The npm lock audit reported **0 vulnerabilities across 186 dependencies**.
- Actionlint passed all three workflows; coverage-floor comparison against Phase 2
  passed, and the existing Python environment reports no broken requirements.

Local evidence is under ignored `.runtime/`: `phase3-complete-gates.log`,
`test-results.xml`, `coverage.xml`, `htmlcov/`, `phase3-android.log`,
`phase3-android-evidence.json`, `phase3-pip-audit.json`, `phase3-npm-audit.json`,
`phase3-transport-audit.json` and the targeted test logs.

## Remaining verification and risk

Hosted Windows/Linux CI and CodeQL have not run. There was no physical-phone/Wi-Fi
test, Android UI/Keystore instrumentation, live Android pin-handshake test, new
signed build, installed-desktop review or real-model/GPU evaluation. Release
verification material and existing authentication/pinning/firewall boundaries
were preserved.

LAN denial of service remains possible within bounded resources. The bearer
credential remains shared across paired phones; rotation revokes all of them.
Changed-pin renewal requires explicit trust migration and protects unsent work;
it is not a cryptographic predecessor-proof scheme. Local logs are bounded and
privacy-safe, not encrypted or tamper-evident. See the threat model for endpoint,
filesystem race, dependency and compromised-signing-key risks.
