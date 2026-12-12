# Contributing to naadan.ai

Use an issue for a reproducible bug or a proposed change. Include the component
(desktop, phone bridge, Android or release tooling), the version or commit, and
the behavior you expected. For a vulnerability, use the private reporting
instructions. Project discussions follow the code of conduct.
[Security policy](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md)

## Windows development

Use Python 3.12 and a separate development profile. From the repository root,
set up the locked quality environment and install the browser used by the
website tests. These setup commands download development dependencies.

```powershell
py -3.12 -m venv .runtime\quality-venv
.runtime\quality-venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps --no-build-isolation -e .
npm ci --ignore-scripts
python -m playwright install chromium
$env:NAADAN_DATA_DIR = Join-Path (Get-Location) '.runtime\dev-profile'
```

Run `python scripts/check.py` for lint, formatting, architecture, types and
the Windows regression suite. Run `python -m pre_commit run --all-files` for
repository hooks. Work on a branch and keep changes small enough to review
independently. Run the test for the affected behavior while developing.
[Quality gates](docs/QUALITY.md) · [Architecture](docs/ARCHITECTURE.md)

## Developing on non-Windows

From a Linux or macOS checkout, the following command sequence exercises
platform services, phone identity, preferences, lesson diagrams, key rotation
and update verification. It uses Python 3.12 and the constraints from the
project lock. Run it from the repository
root so the source and tests come from the same commit.

```sh
python3.12 -m venv .runtime/portable-venv
. .runtime/portable-venv/bin/activate
python -m pip install -c requirements.lock pytest psutil cryptography markdown-it-py
python -m pytest -q -c pytest-portable.ini
```

Linux/macOS users can work on headless logic. The POSIX process runner uses
process groups. Windows supplies Job Objects, DPAPI account protection,
read-only UI Automation, the desktop installer and firewall configuration.
Use Windows to validate changes that depend on those services. Current test
results and configured CI jobs are recorded separately.
[Verification summary](artifacts/VERIFICATION.md) · [CI workflow](.github/workflows/ci.yml)

## Documentation and verification records

Keep only the verification summary under `artifacts/` in the application branch.
Work on an export of the selected reports in a separate directory. Exclude
private recovery files, credentials, screenshots and live profile data. Check
the result manually for identifying details before sharing it.

```sh
python scripts/scrub_evidence.py --write .runtime/report-export
python scripts/scrub_evidence.py .runtime/report-export README.md mobile/README.md
python scripts/check_readme_links.py
```

The scrubber accepts repeated `--identifier` options for local account aliases.
Check mode exits with an error when a replacement is needed. For live link
checks, add `--online --repository OWNER/REPO` using the repository slug.
The CI job supplies its own slug.

## Android development

Use the Gradle wrapper under `mobile/android/` and follow the Android quality
guide for JDK and SDK requirements. JVM tests and lint can use the unsigned
validation configuration. Emulator tests use a separate application ID and
private test storage. Access to a release signing identity is needed only when
producing an official signed build.
[Android quality](docs/ANDROID-QUALITY.md) · [Release procedure](docs/RELEASING.md)

## Submitting a pull request

Describe the problem, what changes for the user and which checks actually ran.
For a UI change, an image using synthetic data can help explain the result.
Include a regression test for behavior changes and identify device, OS or model
checks that still need a run. Keep production chats, local evidence dumps,
credentials and signing material outside submissions. For changes to pairing,
updates or storage, describe how existing identities and user data are handled.
