"""Check production size, headless controllers and explicit exception boundaries."""

from __future__ import annotations

import argparse
import ast
import sys
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.architecture_exceptions import HelperPolicy, boundary_contract, import_bindings

ROOT = Path(__file__).resolve().parents[1]

SAFE_HELPERS = frozenset({"local_foundry.diagnostics:safe_ui_failure"})
QT_PACKAGES = frozenset({"PySide6", "PyQt5", "PyQt6", "PySide2"})
BROAD_EXCEPTIONS = frozenset({"Exception", "BaseException", "ExceptionGroup", "BaseExceptionGroup"})


@dataclass(frozen=True)
class Limits:
    module: int = 400
    class_: int = 300
    function: int = 50


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    code: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.code} {self.message}"


def _span(node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
    return (node.end_lineno or node.lineno) - first + 1


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _exception_names(node: ast.expr | None) -> set[str]:
    if isinstance(node, ast.Tuple):
        return set().union(*(_exception_names(item) for item in node.elts))
    return {_name(node)} if node is not None else set()


def _body_nodes(nodes: Iterable[ast.AST]) -> Iterable[ast.AST]:
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield node
        yield from _body_nodes(ast.iter_child_nodes(node))


def _silent(handler: ast.ExceptHandler) -> bool:
    return all(
        isinstance(node, (ast.Pass, ast.Continue, ast.Break))
        or isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        for node in handler.body
    )


def _catch_findings(
    handler: ast.ExceptHandler,
    path: str,
    scope: str,
    boundaries: frozenset[str],
    boundary: Sequence[ast.stmt],
    helper_policy: HelperPolicy,
) -> list[Finding]:
    findings = []
    if handler.type is None:
        findings.append(Finding(path, handler.lineno, "BARE_EXCEPT", "Bare except is forbidden."))
    names = _exception_names(handler.type)
    if names & {"BaseException", "BaseExceptionGroup"}:
        findings.append(Finding(path, handler.lineno, "BASE_EXCEPTION", "Use finally for interrupt cleanup."))
    elif names & BROAD_EXCEPTIONS:
        if scope not in boundaries:
            findings.append(
                Finding(
                    path, handler.lineno, "BROAD_EXCEPT", "Broad catches require an explicit entry boundary."
                )
            )
        logged, surfaced = boundary_contract(handler, boundary, helper_policy)
        if not logged:
            findings.append(
                Finding(
                    path,
                    handler.lineno,
                    "UNSAFE_LOG",
                    "Boundary must call log_unexpected with fixed context.",
                )
            )
        if not surfaced:
            findings.append(
                Finding(path, handler.lineno, "UNSAFE_SURFACE", "Boundary must surface a fixed safe message.")
            )
    if _silent(handler):
        findings.append(Finding(path, handler.lineno, "SILENT_EXCEPT", "Exception handling cannot be empty."))
    return findings


def _walk(
    node: ast.AST,
    path: str,
    module: str,
    scope: str,
    limits: Limits,
    boundaries: frozenset[str],
    boundary: Sequence[ast.stmt] = (),
    helper_policy: HelperPolicy | None = None,
) -> list[Finding]:
    if helper_policy is None:
        helper_policy = HelperPolicy({}, SAFE_HELPERS)
    findings = []
    for item in ast.iter_child_nodes(node):
        nested_scope = scope
        if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            nested_scope = f"{scope}.{item.name}" if scope else item.name
            maximum = limits.class_ if isinstance(item, ast.ClassDef) else limits.function
            if _span(item) > maximum:
                kind = "CLASS_SIZE" if isinstance(item, ast.ClassDef) else "FUNCTION_SIZE"
                findings.append(
                    Finding(
                        path, item.lineno, kind, f"{nested_scope} is {_span(item)} lines; limit {maximum}."
                    )
                )
        if isinstance(item, ast.ExceptHandler):
            findings.extend(
                _catch_findings(item, path, f"{module}:{scope}", boundaries, boundary, helper_policy)
            )
        if isinstance(item, (ast.With, ast.AsyncWith)) and any(
            isinstance(context.context_expr, ast.Call) and _name(context.context_expr.func) == "suppress"
            for context in item.items
        ):
            findings.append(Finding(path, item.lineno, "SILENT_SUPPRESS", "Handle and log cleanup failures."))
        body = item.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) else boundary
        findings.extend(_walk(item, path, module, nested_scope, limits, boundaries, body, helper_policy))
    return findings


def check_source(
    source: str,
    *,
    path: str,
    module: str,
    limits: Limits = Limits(),
    boundaries: frozenset[str] = frozenset(),
    safe_helpers: frozenset[str] = SAFE_HELPERS,
) -> list[Finding]:
    findings = []
    lines = len(source.splitlines())
    if lines > limits.module:
        findings.append(Finding(path, 1, "MODULE_SIZE", f"Module is {lines} lines; limit {limits.module}."))
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [*findings, Finding(path, error.lineno or 1, "SYNTAX", "Invalid Python syntax.")]
    policy = HelperPolicy(import_bindings(tree, module), safe_helpers)
    return [*findings, *_walk(tree, path, module, "", limits, boundaries, helper_policy=policy)]


def _imports(tree: ast.AST, module: str, *, package: bool) -> set[str]:
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = module.split(".") if package else module.split(".")[:-1]
                base = ".".join([*parent[: len(parent) - node.level + 1], *([base] if base else [])])
            imports.add(base)
            imports.update(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")
        elif (
            isinstance(node, ast.Call)
            and _name(node.func) in {"import_module", "__import__"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            imports.add(node.args[0].value)
    return imports


def _controller(module: str) -> bool:
    parts = module.split(".")
    return bool({"controllers", "presenters"} & set(parts)) or parts[-1].endswith(
        ("_controller", "_presenter")
    )


def _qt_chain(module: str, graph: dict[str, set[str]], visited: frozenset[str] = frozenset()) -> list[str]:
    if module in visited:
        return []
    for dependency in sorted(graph.get(module, set())):
        if dependency.partition(".")[0] in QT_PACKAGES:
            return [module, dependency]
        chain = _qt_chain(dependency, graph, visited | {module})
        if chain:
            return [module, *chain]
    return []


def _policy_values(source: str, key: str) -> frozenset[str]:
    document = tomllib.loads(source)
    values = document.get("tool", {}).get("naadan", {}).get("architecture", {}).get(key, [])
    if not isinstance(values, list) or not all(isinstance(value, str) and ":" in value for value in values):
        raise ValueError("Exception boundaries must be a list of module:function identifiers.")
    return frozenset(values)


def read_boundaries(source: str) -> frozenset[str]:
    return _policy_values(source, "exception_boundaries")


def check_project(root: Path, *, limits: Limits = Limits()) -> list[Finding]:
    production = root / "local_foundry"
    if not production.is_dir():
        raise ValueError("The repository must contain local_foundry.")
    config = root / "pyproject.toml"
    policy_source = config.read_text(encoding="utf-8") if config.is_file() else ""
    boundaries = read_boundaries(policy_source)
    helpers = SAFE_HELPERS | _policy_values(policy_source, "safe_message_helpers")
    graph: dict[str, set[str]] = {}
    locations: dict[str, str] = {}
    findings = []
    for path in sorted(production.rglob("*.py")):
        relative = path.relative_to(root)
        parts = list(relative.with_suffix("").parts)
        package = parts[-1] == "__init__"
        module = ".".join(parts[:-1] if package else parts)
        display = relative.as_posix()
        source = path.read_text(encoding="utf-8")
        findings.extend(
            check_source(
                source,
                path=display,
                module=module,
                limits=limits,
                boundaries=boundaries,
                safe_helpers=helpers,
            )
        )
        try:
            graph[module] = _imports(ast.parse(source), module, package=package)
        except SyntaxError:
            # check_source already records this parse failure without exposing source text.
            graph[module] = set()
        locations[module] = display
    for module in sorted(graph):
        if _controller(module) and (chain := _qt_chain(module, graph)):
            findings.append(Finding(locations[module], 1, "QT_CONTROLLER", " -> ".join(chain)))
    return findings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    arguments = parser.parse_args(argv)
    try:
        findings = check_project(arguments.root)
    except (OSError, ValueError, TypeError):
        print("Architecture check could not read valid repository configuration.")
        return 1
    for finding in findings:
        print(finding)
    if findings:
        print(f"Architecture check failed: {len(findings)} finding(s).")
        return 1
    print("Architecture size, exception and headless-controller checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
