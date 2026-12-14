"""Reject a missing, invalid or decreased coverage floor in a reviewed change."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CoverageFloorError(ValueError):
    """The coverage configuration or comparison cannot be trusted."""


def read_floor(source: str, *, allow_missing: bool = False) -> Decimal:
    """Read a percentage floor without accepting booleans or implicit defaults."""
    try:
        document = tomllib.loads(source)
        value = document["tool"]["coverage"]["report"]["fail_under"]
    except tomllib.TOMLDecodeError as error:
        raise CoverageFloorError("Coverage configuration is not valid TOML.") from error
    except KeyError as error:
        if allow_missing:
            return Decimal(0)
        raise CoverageFloorError("Current coverage configuration must declare fail_under.") from error
    except TypeError as error:
        raise CoverageFloorError("Coverage configuration must use TOML tables.") from error
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CoverageFloorError("Coverage fail_under must be a number.")
    try:
        floor = Decimal(str(value))
    except InvalidOperation as error:
        raise CoverageFloorError("Coverage fail_under must be a finite number.") from error
    if not floor.is_finite() or not Decimal(0) < floor <= Decimal(100):
        raise CoverageFloorError("Coverage fail_under must be greater than zero and at most 100.")
    return floor


def compare_floors(current_source: str, base_source: str) -> tuple[Decimal, Decimal]:
    """Allow the first measured floor, then require it to stay level or increase."""
    current = read_floor(current_source)
    previous = read_floor(base_source, allow_missing=True)
    if current < previous:
        raise CoverageFloorError(f"Coverage floor decreased from {previous}% to {current}%.")
    return current, previous


def base_configuration(base_ref: str) -> str:
    """Read the committed configuration; an invalid or unavailable ref fails closed."""
    if not re.fullmatch(r"[A-Za-z0-9_./^~{}@+\-]+", base_ref) or base_ref.startswith("-"):
        raise CoverageFloorError("The comparison reference is not a supported Git revision.")
    executable = shutil.which("git")
    if executable is None:
        raise CoverageFloorError("Git is required to verify the previous coverage floor.")
    try:
        # The executable is resolved locally, the revision is validated, and no shell is used.
        result = subprocess.run(  # noqa: S603
            [executable, "show", f"{base_ref}:pyproject.toml"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise CoverageFloorError("Cannot read pyproject.toml at the comparison reference.") from error
    return result.stdout


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", required=True, help="Trusted Git revision before this change")
    arguments = parser.parse_args(argv)
    try:
        current_source = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        current, previous = compare_floors(current_source, base_configuration(arguments.base_ref))
    except (CoverageFloorError, OSError) as error:
        print(f"Coverage floor check failed: {error}", file=sys.stderr)
        return 1
    print(f"Coverage floor: {current}% (previous: {previous}%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
