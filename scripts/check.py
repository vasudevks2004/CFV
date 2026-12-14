"""Run the complete local quality gates and retain their real output locally."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATHS = ("local_foundry", "tests", "scripts", "postman")
COMMANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Lint", ("-m", "ruff", "check", *SOURCE_PATHS)),
    ("Formatting", ("-m", "ruff", "format", "--check", *SOURCE_PATHS)),
    ("Architecture", ("scripts/check_architecture.py",)),
    (
        "Type checking",
        (
            "-m",
            "mypy",
            "local_foundry",
            "scripts/check_coverage_floor.py",
            "scripts/check_architecture.py",
            "scripts/check.py",
            "scripts/release_assets.py",
            "scripts/release_evidence.py",
            "scripts/release_key_rotation.py",
            "scripts/check_readme_links.py",
            "scripts/scrub_evidence.py",
        ),
    ),
    (
        "Complete regression and coverage",
        (
            "-m",
            "pytest",
            "--cov=local_foundry",
            "--cov-config=pyproject.toml",
            "--cov-report=term-missing",
            "--cov-report=xml:.runtime/coverage.xml",
            "--cov-report=html:.runtime/htmlcov",
            "--junitxml=.runtime/test-results.xml",
        ),
    ),
)


def main() -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    runtime = ROOT / ".runtime"
    runtime.mkdir(exist_ok=True)
    environment = os.environ.copy()
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    environment["COVERAGE_FILE"] = str(runtime / ".coverage")
    with (runtime / "quality-checks.log").open("w", encoding="utf-8") as handle:
        handle.write("Real check output · " + datetime.now(UTC).isoformat() + "\n")
        for heading, arguments in COMMANDS:
            title = "\n## " + heading + "\n"
            print(title, flush=True)
            handle.write(title)
            handle.flush()
            try:
                # Only fixed commands run through this environment's interpreter; no shell is used.
                result = subprocess.run(  # noqa: S603
                    [sys.executable, *arguments],
                    check=False,
                    cwd=ROOT,
                    env=environment,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as error:
                message = f"Unable to start check: {error}\nExit code: 1\n"
                print(message, flush=True)
                handle.write(message)
                return 1
            print(result.stdout, flush=True)
            handle.write(result.stdout + f"\nExit code: {result.returncode}\n")
            handle.flush()
            if result.returncode:
                return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
