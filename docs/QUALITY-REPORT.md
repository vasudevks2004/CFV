# naadan.ai quality report

**12 December 2026 · Windows desktop, phone bridge and Android companion**

Windows statement coverage rose **5.71 percentage points**. The suite left
**204 fewer statements untested** even as the application grew. The scorecard
records the original local measurements. Later hosted results follow separately.

## GitHub checks on 14 December 2026

All 41 jobs across the six phase branches passed after fixes to the Linux test
libraries, Windows preview file types and Android build. The Windows tray test
timed out once on Phase 4. It passed ten local repetitions and the
[Phase 4 retry](https://github.com/vasudevks2004/CFV/actions/runs/49290980596)
at the same commit. The timeout may be intermittent.

| Combined phase commit `5b0ff9d` | Hosted result |
| --- | --- |
| [Windows](https://github.com/vasudevks2004/CFV/actions/runs/49290999086/job/151658116330) | 967 passed, no skips, 86.52% statement coverage |
| [Ubuntu](https://github.com/vasudevks2004/CFV/actions/runs/49290999086/job/151658116500) | 696 passed, 39 skipped, 28 README links checked |
| [Headless Ubuntu and macOS, Android build and emulator](https://github.com/vasudevks2004/CFV/actions/runs/49290999086) | 160 passed and 7 skipped per headless job. Android lint, JVM tests, optimized build and both device modes passed. |
| [Dependency audit](https://github.com/vasudevks2004/CFV/actions/runs/49290999135) and [CodeQL](https://github.com/vasudevks2004/CFV/actions/runs/49290999009) | Both workflows passed. |

An isolated Android 17 emulator also exercised local network permission denial,
grant and revocation. Physical phone pairing and the release publication event
remain outside these measurements.

## Before and after

The baseline is `bd60b0a`, immediately before Phase 1. The result is `0ac0b1c`,
the end of Phase 6. Each measure retains its own unit. There is no combined
grade because the project has no agreed weighting for these measures.

| Area and measure | Before | After | Proof |
| --- | ---: | ---: | --- |
| Security · Python base pins with a known advisory | 1 of 52 | 0 of 87 | [Audit and security tests](#security) |
| Maintainability · Python modules, classes and functions over limit | 6 + 8 + 33 = **47** | **0** | [Architecture gate](#maintainability) |
| Test coverage · Windows application statements | 8,132 / 10,061 **(80.83%)** | 11,090 / 12,815 **(86.54%)** | [Coverage and JUnit XML](#test-coverage) |
| Process · GitHub workflows and pre-commit hooks | 0 workflows, 0 hooks | 4 workflows, 6 hooks | [CI inventory](#process-and-ci) |
| Documentation · specified guides and templates present | 0 of 7 guides, 0 of 3 templates | 7 of 7 guides, 3 of 3 templates | [File and link checks](#documentation) |
| Hygiene · files containing Windows profile paths in both READMEs and `artifacts/` | 18 | 0 | [Git scans](#hygiene) |

## Reproduce the comparison

Use a fresh PowerShell session at the Phase 6 checkout with the
[quality environment](QUALITY.md) active. Both source commits must be available.
This exports the original code and tests to a new ignored directory. Use an
unused directory name for a repeat run. The final command checks that the
installed website tools can be shared across snapshots.

```powershell
$before = git rev-parse --verify 'bd60b0a974d8^{commit}'
$after  = git rev-parse --verify '0ac0b1c1b645^{commit}'
$base = '.runtime/qr-bd60b0a'
git archive --format=zip --output="$base.zip" $before -- local_foundry tests scripts mobile web-tools templates postman pyproject.toml README.md package.json package-lock.json requirements.lock
Expand-Archive -LiteralPath "$base.zip" -DestinationPath $base
git diff --exit-code $before $after -- package-lock.json web-tools
```

## Security

The two Windows scans used `pip-audit` 2.10.1 and the same advisory service.
The original `setuptools==81.0.0` had **two distinct advisory IDs**.
`PYSEC-2026-3447` appeared twice and `GHSA-xmj3-9gf7-h52w` once. The revised
lock pins `84.1.0`. Neither scan skipped a dependency.

```powershell
python -m pip_audit --version
foreach ($lock in "$base/requirements.lock", 'requirements.lock') {
    $audit = python -m pip_audit --strict --no-deps --disable-pip -r $lock --format json | ConvertFrom-Json
    if (-not $audit.dependencies) { throw "Incomplete audit for $lock" }
    $deps = $audit.dependencies
    $affected = @($deps | Where-Object { $_.vulns.Count })
    $skipped = @($deps | Where-Object { $_.skip_reason })
    "$lock — $($affected.Count) affected, $($deps.Count) pins, $($skipped.Count) skipped"
    $affected | ForEach-Object { $_.vulns.id } | Sort-Object -Unique
}
```

The baseline audit exited with a finding. The final scan exited cleanly.
The comparison covers explicit pins on the audit date. The lock files lack
complete package hashes. The audit excludes the
[optional image environment](QUALITY.md#updating-dependencies), which retains
older build tooling for Torch compatibility.

Previously, all eight listener slots could await authentication. The bridge
now permits four pending clients within eight total, including during listener
replacement. Five authentication failures start a per-source delay capped at
300 seconds. The desktop verification key retained the same Git blob ID.

```powershell
git show "$($before):local_foundry/mobile_bridge.py" | Select-String 'BoundedSemaphore|401'
git show "$($after):local_foundry/phone_limits.py"
git rev-parse "$($before):scripts/desktop-release-public.key" "$($after):scripts/desktop-release-public.key"
python -m pytest -q tests/test_phone_limits.py tests/test_phone_hardening.py tests/test_phone_audit.py tests/test_phone_identity_maintenance.py
python -m pytest -q tests/test_release_evidence.py tests/test_release_key_rotation.py tests/test_release_manifest_properties.py tests/test_release_update.py
```

The phone selection passed **32/32** and the release selection **57/57**.
Both are subsets of the Windows suite. The tests use loopback TLS or fixtures.
Paired phones still share one credential, and LAN resource exhaustion remains
possible. Key transition tests exercise a separate design. Deployed clients
still trust the existing key. [Threat model](THREAT-MODEL.md) · [Release procedure](RELEASING.md)

## Maintainability

The Phase 6 checker applied the same 400-line module, 300-line class and
50-line function limits to both versions of `local_foundry/`. It also found
**44 → 0** broad catches outside approved boundaries and **22 → 0** silent
handlers. Approved entry points may still catch and report unexpected errors.

```powershell
foreach ($tree in $base, '.') {
    $findings = @(python scripts/check_architecture.py --root $tree)
    $findings | Where-Object { $_ -match ':\d+: [A-Z_]+ ' } | Group-Object { ($_ -split ' ')[1] } | Select-Object Name, Count
    $findings[-1]
}
foreach ($rev in $before, $after) {
    @(git show "$($rev):local_foundry/app.py").Count
    @(git show "$($rev):mobile/android/app/src/main/java/ai/naadan/mobile/MainActivity.java").Count
}
```

The baseline checker exits nonzero. The desktop entry file shrank from 2,660
to 113 lines and the Android activity from 1,286 to 73. Responsibilities moved
to [other modules](ARCHITECTURE.md). File lengths cannot establish low
coupling or behavioral equivalence. The automated size gate covers Python
application code only.

## Test coverage

| Windows suite | Passed | Failed | Skipped | Uncovered statements |
| --- | ---: | ---: | ---: | ---: |
| Original commit, fresh export | 627 | 2 | 1 | 1,929 |
| Phase 6, complete local run | 964 | 0 | 1 | 1,725 |

The baseline was measured again because an earlier development report came
from an edited tree. Both runs used Python 3.12 and coverage.py 7.18 with the
parent Qt process offscreen. The coverage XML counts executable statements
in `local_foundry`. A failing test can still execute covered lines.

```powershell
$python = (Get-Command python).Source
$env:QT_QPA_PLATFORM = 'offscreen'
$env:NAADAN_TOOL_HOME = (Get-Location).Path
$env:NAADAN_DATA_DIR = Join-Path (Get-Location) '.runtime/qr-baseline-profile'
Push-Location $base
try {
    & $python -m pytest -q --cov=local_foundry --cov-report=term --cov-report=xml:coverage.xml --junitxml=test-results.xml
    $env:QT_QPA_PLATFORM = 'windows'
    & $python -m pytest -q tests/test_desktop_lifecycle_process.py --junitxml=native-window.xml
} finally {
    Pop-Location
    $env:QT_QPA_PLATFORM = 'offscreen'
    $env:NAADAN_TOOL_HOME = $null
    $env:NAADAN_DATA_DIR = $null
}
python scripts/check.py
foreach ($dir in $base, '.runtime') {
    $cov = ([xml](Get-Content -Raw "$dir/coverage.xml")).coverage
    $suite = ([xml](Get-Content -Raw "$dir/test-results.xml")).testsuites.testsuite
    $covered = [int]$cov.'lines-covered'
    $total = [int]$cov.'lines-valid'
    $passed = [int]$suite.tests - $suite.failures - $suite.errors - $suite.skipped
    "$dir — $covered/$total ($([math]::Round(100 * $covered / $total, 2))%), $($total - $covered) missed"
    "$passed passed, $($suite.failures) failed, $($suite.errors) errors, $($suite.skipped) skipped"
}
```

Both original failures checked native window visibility under offscreen Qt.
All six original lifecycle tests passed in a separate native Windows run.
The final suite uses native child windows for these assertions. This explains
the change in results without establishing a desktop reopening fix.

Both Windows runs skipped `test_redirected_payload_is_rejected` because the
account could not create a symlink. That test passed in the Ubuntu WSL run of
`python -m pytest -q -c pytest-portable.ini`, with 160 passes and seven
Windows-only skips. Ubuntu counts are separate. Windows coverage XML shows
zero executed lines in `image_worker.py`, `launch_config.py` and
`process_posix.py`. Branch coverage, Android coverage and model accuracy
were not measured.

## Process and CI

```powershell
foreach ($rev in $before, $after) {
    @(git ls-tree -r --name-only $rev -- .github/workflows/).Count
    @(git grep -E '^[[:space:]]*- id: ' $rev -- .pre-commit-config.yaml).Count
}
actionlint
python -m pre_commit run --all-files
```

[Application CI](../.github/workflows/ci.yml), [dependency audits](../.github/workflows/security.yml),
[CodeQL](../.github/workflows/codeql.yml) and [release evidence](../.github/workflows/release-evidence.yml)
passed Actionlint locally. All six hooks passed. The [Android checks](ANDROID-QUALITY.md)
recorded 61 passing JVM tests and zero issues in both lint reports.

```powershell
Push-Location mobile/android
try {
    .\gradlew.bat -PunsignedRelease=true --warning-mode=fail :app:lintDebug :app:lintRelease :app:testDebugUnitTest --rerun
    $suites = Get-ChildItem app/build/test-results/testDebugUnitTest/TEST-*.xml |
        ForEach-Object { ([xml](Get-Content -Raw $_.FullName)).testsuite }
    $suites | Measure-Object -Property tests, failures, errors, skipped -Sum | Format-Table Property, Sum
    Get-ChildItem app/build/reports/lint-results-*.xml | ForEach-Object {
        $issues = ([xml](Get-Content -Raw $_.FullName)).SelectNodes('//issue')
        "$($_.Name) — $($issues.Count) issues"
    }
} finally { Pop-Location }
```

The original local comparison excluded hosted CI, macOS, CodeQL analysis,
release publication, physical phones and signed production installations.
See [the later hosted checks](#github-checks-on-14-december-2026) for subsequent results.

## Documentation

The inventory measures presence of the named guides and templates. The
original repository already had other documentation. Both READMEs referenced
an untracked APK path in inline code. The current versions point to Releases.

```powershell
foreach ($rev in $before, $after) {
    git ls-tree -r --name-only $rev -- CONTRIBUTING.md CODE_OF_CONDUCT.md SECURITY.md docs/ARCHITECTURE.md docs/QUALITY.md docs/THREAT-MODEL.md docs/RELEASING.md
    git ls-tree -r --name-only $rev -- .github/ISSUE_TEMPLATE/ .github/pull_request_template.md
    git grep -Fl 'dist/naadan-ai-android.apk' $rev -- README.md mobile/README.md
    git ls-tree -r --name-only $rev -- dist/naadan-ai-android.apk
}
```

The Phase 6 check found **28 rendered links, zero errors** across both READMEs,
including two distinct remote destinations. Run
`python scripts/check_readme_links.py --online --repository OWNER/REPO` with
the repository slug, or use **Check public documentation and README links**
in the Linux Python job. A working Releases link cannot establish that an APK
is available or that every instruction works on a fresh machine.

## Hygiene

The source tree went from **84 tracked evidence files to one**
[verification summary](../artifacts/VERIFICATION.md). Independent snapshot
`6024353` contains 84 scrubbed reports. Its profile-path scan also returned
zero matches. Fetch `codex/verification-evidence` if the snapshot is absent.

```powershell
foreach ($rev in $before, $after, '6024353') {
    @(git ls-tree -r --name-only $rev -- artifacts/).Count
    @(git grep -IilE '[a-z]:[\\/]+Users[\\/]+' $rev -- README.md mobile/README.md artifacts/).Count
}
python scripts/scrub_evidence.py README.md mobile/README.md artifacts/VERIFICATION.md
```

This scan counts matching files and cannot detect every form of personal
information. The public owner handle remains in `CODEOWNERS` for review
routing. At verification time GitHub `main` still pointed to `bd60b0a`.
The local cleanup leaves the original public files and earlier history intact.
