# Quality gates

The application remains offline. Dependency downloads, vulnerability databases and
GitHub Actions are development and CI activities; they add no network access to
the desktop application or phone bridge.

Use Python 3.12 and a fresh development environment before running the checks.
Keep an existing environment that contains the optional image backend separate:

```powershell
py -3.12 -m venv .runtime\quality-venv
.runtime\quality-venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
python -m pre_commit install
python -m pre_commit run --all-files
```

Pre-commit uses the activated environment and the exact tool versions recorded in
`requirements.lock`. It checks Ruff rules, Ruff formatting, application types,
architecture boundaries, YAML syntax and potential secrets. It does not create a separate environment with
a different mypy or incomplete Qt dependencies. Run it from an activated venv;
invoking only the pre-commit executable by its path does not activate that venv.

## Checks

Run `python scripts/check.py` for all five local gates in order. It stops at the
first failure and records real output in `.runtime/quality-checks.log`. XML/HTML
coverage, coverage data and test reports also stay under ignored `.runtime/`.
The runner defaults Qt to offscreen and preserves an explicitly chosen Qt
platform. It does not change the parent shell's environment.

The individual commands are:

```powershell
python -m ruff check local_foundry tests scripts postman
python -m ruff format --check local_foundry tests scripts postman
python scripts/check_architecture.py
python -m mypy local_foundry scripts/check_coverage_floor.py scripts/check_architecture.py scripts/check.py scripts/release_assets.py scripts/release_evidence.py scripts/release_key_rotation.py scripts/check_readme_links.py scripts/scrub_evidence.py
$env:QT_QPA_PLATFORM = 'offscreen'
$env:COVERAGE_FILE = '.runtime/.coverage'
python -m pytest --cov=local_foundry --cov-config=pyproject.toml --cov-report=term-missing --cov-report=xml:.runtime/coverage.xml --cov-report=html:.runtime/htmlcov --junitxml=.runtime/test-results.xml
python -m pip_audit -r requirements.lock --strict
npm ci --ignore-scripts
npm audit --audit-level=low
```

Android checks use the Gradle wrapper and JDK version required by the checked-in
Android Gradle plugin. The Android CI job runs unit tests and lint without a
private release signing identity. It must not change the public desktop release
verification key or create a replacement signing identity.

The Windows job is the primary application check. Ubuntu runs the portable
regression selection and checks both READMEs, including online links. A
separate Linux and macOS matrix runs `python -m pytest -q -c pytest-portable.ini`
with a minimal dependency set. These checks cover supporting logic only.
The [contributor guide](../CONTRIBUTING.md#developing-on-non-windows) includes
the setup commands. Offscreen Qt checks leave manual Windows desktop review
and physical Android device testing to separate runs.

## Coverage

The [desktop architecture](ARCHITECTURE.md) guard also enforces production
module/class/function limits of 400/300/50 lines, headless controllers and
reviewed exception entry boundaries. It runs locally, in pre-commit and in CI.

Coverage measures the `local_foundry` package, including unimported modules, using
the full Windows test run. Its initial floor is established from a measured run,
not guessed. `tool.coverage.report.fail_under` in `pyproject.toml` is the minimum;
raise it when the test suite improves. The configured floor must not be lowered
to make a change pass. The CI coverage artifact is a measurement, not proof that
every behavior is exercised.

`python scripts/check_coverage_floor.py --base-ref <trusted-previous-ref>` checks
the current floor against the committed configuration before the change. A lower
floor, missing current floor, invalid percentage or unavailable comparison ref
fails the check. Only a valid earlier configuration without a coverage floor is
treated as the first adoption of the gate. CI fetches the comparison ref rather
than silently skipping this check when history is unavailable.

## Secret detection

`.secrets.baseline` contains secret hashes and locations, never secret values.
Existing findings are reviewed test credentials, public verification material,
dependency integrity hashes and evaluation fixtures. A baseline entry does not
authorize adding another credential. New findings fail the hook and need human
review. Never baseline a live key or a private signing identity.

The scanner runs with `--no-verify`, so candidate values are not sent to external
verification services. Only vendored third-party assets under
`local_foundry/assets/vendor/` are excluded; application code, tests, scripts,
configuration and documentation remain scanned. The separate repository
publication audit reviewed the existing vendored files before this exclusion was
added. Vendored dependency changes still require package audits and source review.

To review or refresh findings after intentional changes, activate the pinned
environment and run:

```powershell
python -m detect_secrets scan --no-verify --baseline .secrets.baseline
python -m detect_secrets audit .secrets.baseline
```

Review the generated output before replacing the baseline. Do not pipe a new scan
over the only copy of the existing baseline while also reading that baseline.

## Updating dependencies

Dependabot proposes pip, npm, Gradle and GitHub Actions updates for review. Pin
resolved Python versions in `requirements.lock`, preserve platform markers, and
run both OS jobs before merging. Do not mix runtime dependency upgrades into a
behavior-preserving lint refactor. Vulnerability findings are failures to
investigate; they are not silently suppressed or auto-fixed. CodeQL analyzes
Python and Java in CI, separately from runtime execution.

`requirements.txt` and `requirements-images.txt` are discovery wrappers around the
canonical lock files, so dependency updates must not introduce a second set of
pins in the wrappers.

The optional local image backend currently uses Torch 2.11.0 with a
`setuptools<82` requirement. The base build lock uses patched setuptools 84.1.0.
The existing image environment is preserved; it is not silently upgraded to an
incompatible build tool. Audit the base lock in a clean environment such as
`.runtime/phase1-audit-venv`, separately from that existing image environment.
A successful audit of the base lock does not claim that the optional image
environment has no vulnerabilities or that its dependency conflict is solved.
