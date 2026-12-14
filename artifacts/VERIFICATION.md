# Verification summary

The complete desktop suite runs on Windows with Qt in offscreen mode. It tests
chat and draft recovery, project folder policy, process containment, signed
updates, the phone bridge and local browser rendering. Run `python scripts/check.py`
from the repository root with the locked development environment.

## Phase 6 checks

| Check | Local result |
| --- | --- |
| Windows, Python 3.12 | 964 passed, 0 failed, 1 skipped. Coverage was 86.54% against an 86.30% floor. |
| Ubuntu under WSL, Python 3.12 | 160 passed, 0 failed. Seven Windows DPAPI tests skipped. |
| Android | 61 JVM tests passed on a fresh run. Debug and release lint reported zero issues. Gradle reused the unsigned build. |
| Documentation | Both READMEs passed 28 rendered link checks, including two distinct online destinations. |
| Repository | Six hooks passed. The locked Python and npm dependency audits reported no known vulnerabilities. |

Windows could not create the symbolic link for the redirected update payload
test. That test passed on Ubuntu. The headless suite uses `pytest-portable.ini`.
These local runs do not establish macOS results or hosted CI status.

The Android quality checks cover the JVM client, lint and optimized release
assembly. Previous isolated Android emulator runs passed 368 assertions each in
day mode and large-text night mode. Physical-phone use, release runtime behavior
and model accuracy require separate validation.
[Android results](../docs/PHASE4-RESULTS.md) · [Quality gates](../docs/QUALITY.md)

## Historical evidence

The independent branch `codex/verification-evidence` contains 84 scrubbed records
from earlier builds, including failures, benchmarks and diagnostic results.
The snapshot commit is `6024353`. To inspect it
without changing the source checkout, run the following from the project root.

```sh
git fetch origin refs/heads/codex/verification-evidence
git ls-tree -r --name-only FETCH_HEAD -- artifacts
git show FETCH_HEAD:artifacts/VERIFICATION.md
```

The archive preserves historical measurements and limitations. Personal paths,
network details and selected free text have been redacted. The original model
benchmark ran with network connectivity, so offline certification remains open.
Generated evidence stays local by default.
