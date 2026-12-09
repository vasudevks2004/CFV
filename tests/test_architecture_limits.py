"""The architecture gate rejects oversized units and unsafe exception boundaries."""

from pathlib import Path

import pytest

from scripts.check_architecture import Limits, check_project, check_source, main, read_boundaries


def codes(source: str, *, boundaries: frozenset[str] = frozenset()) -> set[str]:
    return {
        finding.code
        for finding in check_source(source, path="sample.py", module="sample", boundaries=boundaries)
    }


def test_limits_include_blank_lines_and_decorators() -> None:
    source = "@decorate\ndef worker():\n" + "    pass\n" * 49
    assert "FUNCTION_SIZE" in codes(source)
    assert "MODULE_SIZE" in codes("\n" * 401)


def test_size_thresholds_accept_exact_limits() -> None:
    source = "class Page:\n" + "    pass\n" * 299
    assert "CLASS_SIZE" not in codes(source)
    assert "CLASS_SIZE" in codes(source + "    pass\n")
    assert "FUNCTION_SIZE" not in codes("def worker():\n" + "    pass\n" * 49)


def test_nested_functions_are_measured_individually() -> None:
    source = "def outer():\n    def inner():\n" + "        pass\n" * 50
    findings = check_source(source, path="sample.py", module="sample")
    assert {finding.message.split()[0] for finding in findings if finding.code == "FUNCTION_SIZE"} == {
        "outer",
        "outer.inner",
    }


@pytest.mark.parametrize("clause", ["except:", "except ValueError:", "except (OSError, ValueError):"])
def test_empty_handlers_are_rejected(clause: str) -> None:
    assert "SILENT_EXCEPT" in codes(f"try:\n    operate()\n{clause}\n    pass\n")


def test_bare_except_is_forbidden_even_if_it_reraises() -> None:
    assert "BARE_EXCEPT" in codes("try:\n    operate()\nexcept:\n    raise\n")


def boundary_source(body: str, caught: str = "Exception") -> str:
    return f"def run():\n    try:\n        operate()\n    except {caught} as error:\n" + "".join(
        f"        {line}\n" for line in body.splitlines()
    )


def test_allowed_boundary_logs_only_context_and_surfaces_safe_text() -> None:
    source = boundary_source(
        'log_unexpected("worker.run", error)\nfailure.emit("The task could not finish.")'
    )
    assert not codes(source, boundaries=frozenset({"sample:run"}))
    assert "BROAD_EXCEPT" in codes(source)


def test_boundary_names_match_the_complete_nested_scope() -> None:
    source = "class Worker:\n" + "".join(
        "    " + line + "\n"
        for line in boundary_source(
            'log_unexpected("worker.run", error)\nfailure.emit("Safe message")'
        ).splitlines()
    )
    assert "BROAD_EXCEPT" in codes(source, boundaries=frozenset({"sample:run"}))
    assert not codes(source, boundaries=frozenset({"sample:Worker.run"}))


@pytest.mark.parametrize("caught", ["BaseException", "BaseExceptionGroup"])
def test_interrupt_cleanup_cannot_be_allowlisted(caught: str) -> None:
    source = boundary_source('log_unexpected("worker.run", error)\nfailure.emit("Safe")', caught)
    assert "BASE_EXCEPTION" in codes(source, boundaries=frozenset({"sample:run"}))


@pytest.mark.parametrize(
    "body, expected",
    [
        ('log_unexpected(str(error), error)\nfailure.emit("Safe")', "UNSAFE_LOG"),
        ('log_unexpected("context", str(error))\nfailure.emit("Safe")', "UNSAFE_LOG"),
        ('log_unexpected("context", error)\nfailure.emit(str(error))', "UNSAFE_SURFACE"),
        ('log_unexpected("context", error)\nmessage = str(error)\nfailure.emit(message)', "UNSAFE_SURFACE"),
        ('log_unexpected("context", error)\nraise', "UNSAFE_SURFACE"),
    ],
)
def test_boundary_cannot_log_or_surface_exception_contents(body: str, expected: str) -> None:
    assert expected in codes(boundary_source(body), boundaries=frozenset({"sample:run"}))


def test_fixed_conditional_message_and_json_reply_are_supported() -> None:
    source = boundary_source(
        'log_unexpected("http.dispatch", error)\n'
        'message = "Stopped" if stopped else "Request failed"\n'
        'self._json(500, {"error": message})'
    )
    assert not codes(source, boundaries=frozenset({"sample:run"}))


def test_boundary_can_return_a_fixed_safe_payload() -> None:
    source = boundary_source('log_unexpected("http.dispatch", error)\nreturn {"error": "Request failed"}')
    assert not codes(source, boundaries=frozenset({"sample:run"}))


def test_fixed_safe_helper_is_supported_without_trusting_arbitrary_functions() -> None:
    source = "from local_foundry.diagnostics import safe_ui_failure\n" + boundary_source(
        'log_unexpected("worker.run", error)\nfailure.emit(safe_ui_failure())'
    )
    assert not codes(source, boundaries=frozenset({"sample:run"}))
    source = boundary_source('log_unexpected("worker.run", error)\nfailure.emit(untrusted_error())')
    assert "UNSAFE_SURFACE" in codes(source, boundaries=frozenset({"sample:run"}))


def test_safe_helpers_require_an_exact_qualified_import_even_when_aliased() -> None:
    source = "from local_foundry.site_job_contracts import _failure_message as public_error\n"
    source += boundary_source('log_unexpected("worker.run", error)\nfailure.emit(public_error(error))')
    arguments = {
        "path": "sample.py",
        "module": "sample",
        "boundaries": frozenset({"sample:run"}),
        "safe_helpers": frozenset({"local_foundry.site_job_contracts:_failure_message"}),
    }
    assert not check_source(source, **arguments)
    source = source.replace("local_foundry.site_job_contracts", "untrusted_module")
    assert "UNSAFE_SURFACE" in {finding.code for finding in check_source(source, **arguments)}


def test_qualified_safe_helpers_support_module_aliases_and_do_not_trust_namesakes() -> None:
    source = "import local_foundry.site_job_contracts as errors\n"
    source += boundary_source(
        'log_unexpected("worker.run", error)\nfailure.emit(errors._failure_message(error))'
    )
    arguments = {
        "path": "sample.py",
        "module": "sample",
        "boundaries": frozenset({"sample:run"}),
        "safe_helpers": frozenset({"local_foundry.site_job_contracts:_failure_message"}),
    }
    assert not check_source(source, **arguments)
    source = source.replace("import local_foundry.site_job_contracts as errors\n", "")
    assert "UNSAFE_SURFACE" in {finding.code for finding in check_source(source, **arguments)}


def test_returning_only_a_status_code_does_not_surface_an_error() -> None:
    source = boundary_source('log_unexpected("worker.run", error)\nreturn 1')
    assert "UNSAFE_SURFACE" in codes(source, boundaries=frozenset({"sample:run"}))


@pytest.mark.parametrize("payload, valid", [('"Safe worker failure"', True), ("str(error)", False)])
def test_deferred_worker_checkpoint_uses_only_safe_error_payload(payload: str, valid: bool) -> None:
    source = boundary_source(f'log_unexpected("worker.run", error)\nmessage = {payload}')
    source += "    checkpoint_phone_job(error=message)\n    changed()\n"
    findings = codes(source, boundaries=frozenset({"sample:run"}))
    assert ("UNSAFE_SURFACE" not in findings) is valid


def test_silent_continue_and_suppress_cannot_hide_cleanup_failures() -> None:
    source = "for item in things:\n    try:\n        operate()\n    except OSError:\n        continue\n"
    assert "SILENT_EXCEPT" in codes(source)
    source = "with contextlib.suppress(OSError):\n    cleanup()\n"
    assert "SILENT_SUPPRESS" in codes(source)


def test_nested_unexecuted_logger_does_not_satisfy_boundary() -> None:
    source = boundary_source(
        'def unused():\n    log_unexpected("worker.run", error)\nfailure.emit("Safe message")'
    )
    assert "UNSAFE_LOG" in codes(source, boundaries=frozenset({"sample:run"}))


def test_syntax_errors_do_not_expose_source_contents() -> None:
    findings = check_source('secret_chat = "private\n', path="sample.py", module="sample")
    assert findings[0].code == "SYNTAX"
    assert "private" not in str(findings[0])


def repository(tmp_path: Path) -> Path:
    package = tmp_path / "local_foundry"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    return package


@pytest.mark.parametrize("import_line", ["import PySide6.QtCore", 'import_module("PySide6.QtWidgets")'])
def test_controller_rejects_direct_and_dynamic_literal_qt_imports(tmp_path: Path, import_line: str) -> None:
    package = repository(tmp_path)
    (package / "chat_controller.py").write_text(import_line, encoding="utf-8")
    assert [finding.code for finding in check_project(tmp_path)] == ["QT_CONTROLLER"]


def test_controller_rejects_transitive_qt_dependency(tmp_path: Path) -> None:
    package = repository(tmp_path)
    presenters = package / "presenters"
    presenters.mkdir()
    (presenters / "__init__.py").write_text("", encoding="utf-8")
    (presenters / "chat.py").write_text("from ..view import Page", encoding="utf-8")
    (package / "view.py").write_text("from PySide6.QtWidgets import QWidget", encoding="utf-8")
    finding = check_project(tmp_path)[0]
    assert finding.code == "QT_CONTROLLER"
    assert finding.message == "local_foundry.presenters.chat -> local_foundry.view -> PySide6.QtWidgets"


def test_headless_controller_and_import_cycles_are_allowed(tmp_path: Path) -> None:
    package = repository(tmp_path)
    (package / "chat_controller.py").write_text("from .domain import Chat", encoding="utf-8")
    (package / "domain.py").write_text("from .chat_controller import Controller", encoding="utf-8")
    assert not check_project(tmp_path)


def test_boundary_configuration_is_explicit_and_validated() -> None:
    source = '[tool.naadan.architecture]\nexception_boundaries = ["sample:Worker.run"]\n'
    assert read_boundaries(source) == frozenset({"sample:Worker.run"})
    with pytest.raises(ValueError, match="module:function"):
        read_boundaries('[tool.naadan.architecture]\nexception_boundaries = "anything"\n')


def test_cli_fails_closed_on_missing_root_and_reports_clean_project(tmp_path: Path, capsys) -> None:
    assert main(["--root", str(tmp_path)]) == 1
    repository(tmp_path)
    assert main(["--root", str(tmp_path)]) == 0
    assert "checks passed" in capsys.readouterr().out


def test_custom_limits_are_used_without_mutating_default_policy() -> None:
    source = "def worker():\n    one()\n    two()\n"
    assert check_source(source, path="sample.py", module="sample", limits=Limits(function=2))
    assert not codes(source)


def test_production_architecture_limits() -> None:
    root = Path(__file__).resolve().parents[1]
    findings = check_project(root)
    assert not findings, "\n".join(str(finding) for finding in findings)
