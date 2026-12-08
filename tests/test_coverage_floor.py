"""The coverage threshold cannot disappear or decrease unnoticed."""

from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import check_coverage_floor as gate


def configuration(value: str) -> str:
    return f"[tool.coverage.report]\nfail_under = {value}\n"


@pytest.mark.parametrize("current", ["71", "71.25", "100"])
def test_accepts_equal_or_higher_floor(current: str) -> None:
    measured, previous = gate.compare_floors(configuration(current), configuration("71"))
    assert measured == Decimal(current)
    assert previous == Decimal(71)


def test_accepts_first_measured_floor() -> None:
    assert gate.compare_floors(configuration("71.25"), "[project]\nname = 'example'\n") == (
        Decimal("71.25"),
        Decimal(0),
    )


def test_rejects_decreased_floor() -> None:
    with pytest.raises(gate.CoverageFloorError, match="decreased"):
        gate.compare_floors(configuration("71.24"), configuration("71.25"))


@pytest.mark.parametrize("value", ["0", "-1", "100.01", "true", "'71'", "nan", "inf"])
def test_rejects_invalid_current_floor(value: str) -> None:
    with pytest.raises(gate.CoverageFloorError):
        gate.read_floor(configuration(value))


def test_rejects_missing_current_floor() -> None:
    with pytest.raises(gate.CoverageFloorError, match="must declare"):
        gate.read_floor("[project]\nname = 'example'\n")


@pytest.mark.parametrize(
    "source",
    ["not valid = =", "[tool.coverage.report]\nfail_under = true", "[tool]\ncoverage = 4"],
)
def test_rejects_invalid_base_configuration(source: str) -> None:
    with pytest.raises(gate.CoverageFloorError):
        gate.compare_floors(configuration("71.25"), source)


@pytest.mark.parametrize("reference", ["--output=bad", "main:other-file", "main\n--bad", ""])
def test_rejects_git_option_or_path_injection(reference: str) -> None:
    with pytest.raises(gate.CoverageFloorError, match="Git revision"):
        gate.base_configuration(reference)


def test_git_failure_does_not_become_zero_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate.shutil, "which", lambda _name: "git")
    failure = gate.subprocess.CalledProcessError(1, ["git", "show"])
    monkeypatch.setattr(gate.subprocess, "run", Mock(side_effect=failure))
    with pytest.raises(gate.CoverageFloorError, match="Cannot read"):
        gate.base_configuration("missing-ref")


def test_missing_git_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate.shutil, "which", lambda _name: None)
    with pytest.raises(gate.CoverageFloorError, match="Git is required"):
        gate.base_configuration("main")


def test_main_reports_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(configuration("70"), encoding="utf-8")
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "base_configuration", lambda _ref: configuration("71"))
    assert gate.main(["--base-ref", "main"]) == 1


def test_main_reports_success(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(configuration("71.25"), encoding="utf-8")
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "base_configuration", lambda _ref: configuration("71"))
    assert gate.main(["--base-ref", "main"]) == 0
