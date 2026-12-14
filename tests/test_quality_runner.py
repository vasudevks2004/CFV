"""Exercise runner sequencing, actual receipts and the inherited Qt setting."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import check as runner


def completed(code: int, output: str) -> runner.subprocess.CompletedProcess[str]:
    return runner.subprocess.CompletedProcess(["python"], code, stdout=output)


def prepare(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, run: Mock) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner.subprocess, "run", run)


def test_runs_and_logs_all_gates(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    outputs = [f"Verified command {index}\n" for index in range(len(runner.COMMANDS))]
    run = Mock(side_effect=[completed(0, output) for output in outputs])
    prepare(monkeypatch, tmp_path, run)

    assert runner.main() == 0

    log = (tmp_path / ".runtime" / "quality-checks.log").read_text(encoding="utf-8")
    assert run.call_count == len(runner.COMMANDS)
    for call, (heading, arguments), output in zip(run.call_args_list, runner.COMMANDS, outputs, strict=True):
        assert call.args[0] == [runner.sys.executable, *arguments]
        assert call.kwargs["cwd"] == tmp_path
        assert call.kwargs["check"] is False
        assert call.kwargs["stderr"] == runner.subprocess.STDOUT
        assert heading in log
        assert output in log
    assert log.count("Exit code: 0") == len(runner.COMMANDS)
    assert not (tmp_path / "artifacts").exists()


@pytest.mark.parametrize("failed_index", range(len(runner.COMMANDS)))
def test_stops_after_first_failed_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failed_index: int
) -> None:
    results = [completed(0, "Passed\n") for _ in range(failed_index)]
    results.append(completed(7, "Actual failure output\n"))
    run = Mock(side_effect=results)
    prepare(monkeypatch, tmp_path, run)

    assert runner.main() == 7
    assert run.call_count == failed_index + 1
    log = (tmp_path / ".runtime" / "quality-checks.log").read_text(encoding="utf-8")
    assert "Actual failure output" in log
    assert "Exit code: 7" in log
    for heading, _arguments in runner.COMMANDS[failed_index + 1 :]:
        assert heading not in log


@pytest.mark.parametrize("explicit", [None, "windows"])
def test_sets_default_qt_without_changing_parent_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, explicit: str | None
) -> None:
    if explicit is None:
        monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    else:
        monkeypatch.setenv("QT_QPA_PLATFORM", explicit)
    monkeypatch.setenv("QUALITY_FIXTURE", "keep-this-setting")
    run = Mock(return_value=completed(0, "Passed\n"))
    prepare(monkeypatch, tmp_path, run)

    assert runner.main() == 0

    for call in run.call_args_list:
        environment = call.kwargs["env"]
        assert environment["QT_QPA_PLATFORM"] == (explicit or "offscreen")
        assert environment["QUALITY_FIXTURE"] == "keep-this-setting"
        assert environment["COVERAGE_FILE"] == str(tmp_path / ".runtime" / ".coverage")
    assert runner.os.environ.get("QT_QPA_PLATFORM") == explicit


def test_start_failure_is_logged_and_stops_runner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = Mock(side_effect=OSError("fixture interpreter unavailable"))
    prepare(monkeypatch, tmp_path, run)

    assert runner.main() == 1
    assert run.call_count == 1
    log = (tmp_path / ".runtime" / "quality-checks.log").read_text(encoding="utf-8")
    assert "fixture interpreter unavailable" in log
    assert "Exit code: 1" in log
    assert "Formatting" not in log


def test_gates_cover_all_sources_and_full_regression() -> None:
    commands = dict(runner.COMMANDS)
    for heading in ("Lint", "Formatting"):
        assert commands[heading][-4:] == ("local_foundry", "tests", "scripts", "postman")
    assert commands["Architecture"] == ("scripts/check_architecture.py",)
    assert "scripts/check_architecture.py" in commands["Type checking"]
    regression = commands["Complete regression and coverage"]
    assert regression[:2] == ("-m", "pytest")
    assert "--cov-config=pyproject.toml" in regression
    assert "--cov-report=xml:.runtime/coverage.xml" in regression
    assert not any(argument.startswith("tests/") for argument in regression)
