# Phase 1: local quality-gate results

Reviewed on 2026-12-08 on `codex/phase1-quality-gates`. Changes remain local;
no push, publication, desktop installation or backend replacement was performed.

## Implemented

- Windows-primary and Ubuntu Python 3.12 CI, with an explicit portable test
  selection on Ubuntu and complete desktop coverage on Windows.
- Android JVM tests and warning-failing debug/release lint, without release keys.
- SHA-pinned workflow actions, minimal workflow permissions, report artifacts,
  pip/Gradle caches, Dependabot, dependency audits and Python/Java CodeQL jobs.
- Ruff's requested rule families, enforced 110-character lines and formatting.
  Existing coordinator complexity and platform-specific lazy imports have
  documented exceptions; security exceptions are limited to reviewed sites.
- `disallow_untyped_defs` and `warn_return_any` for all checked application
  modules and the new quality scripts. Types target the Windows application.
- A measured 81.04% coverage floor and a tested comparison against the previous
  committed floor. Invalid references/configuration fail the comparison.
- Pinned local pre-commit tools, YAML checks and offline secret detection with
  39 audited existing false positives. Candidate secrets are not verified online.
- A complete local check runner that stops on failure and stores output under
  ignored `.runtime/`, plus tests for the runner and coverage comparison.

Formatting, annotations and named thresholds preserve application behavior.
The desktop verification key, Android certificate pinning, pairing protections,
runtime network rules and signing identities were preserved. An independent
AST/configuration review found no demonstrated behavior or security regression.

## Checks actually run

| Check | Local result |
| --- | --- |
| Complete Windows pytest suite | 664 passed, 0 failed/errors, 1 skipped |
| Application statement coverage | 8225 / 10149 lines: 81.04% |
| Ruff lint / formatting | Zero violations; 129 Python files formatted |
| Configured strict mypy checks | Zero issues in 53 source files |
| Pre-commit | All five hooks passed |
| Coverage-floor comparison | Passed against `origin/main` |
| Android JVM unit tests | 16 passed, 0 failures/errors/skips |
| Android debug and release lint | Zero issues; Gradle warnings fail the command |
| Base Python lock audit | 85 dependencies, 0 known vulnerabilities, 0 skipped |
| npm lock audit | 0 known vulnerabilities at all severities |
| Workflow validation | Actionlint 1.7.12: zero findings in three workflows |
| Existing image environment dependency consistency | `pip check` passed |

The skipped Windows test requires symbolic-link privileges unavailable to this
account. The original native-window lifecycle assertions run in isolated native
Windows child processes; the parent Qt test suite remains offscreen.

Evidence remains in `.runtime/quality-checks.log`, `.runtime/coverage.xml`,
`.runtime/htmlcov/`, `.runtime/test-results.xml`, `.runtime/phase1-precommit.log`,
`.runtime/phase1-ci-checks.json`, `.runtime/phase1-pip-audit-isolated.json` and
`.runtime/phase1-final-review.json`.

## Still unverified or open

- Hosted Windows/Ubuntu CI and CodeQL analysis were not run: the user requested
  a local-only update. Fresh hosted dependency installation remains unverified.
- No physical Android device, GPU/model-quality, desktop installer or manual
  desktop interaction checks were performed for this behavior-preserving phase.
- The existing optional Torch 2.11 image environment requires `setuptools<82`.
  Its original setuptools 81.0.0 was retained to preserve the backend. The base
  quality/build lock instead uses patched 84.1.0 and was audited in isolation.
  The base-lock audit does not clear vulnerabilities in the older image
  environment; that environment needs separate dependency work.

The CI configuration is ready for a later authorized push, but this report does
not claim hosted CI is green or that all application behavior is error-free.
