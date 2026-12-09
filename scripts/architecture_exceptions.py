"""Static, explicitly qualified safe-message contracts for exception entry boundaries."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

SURFACE_CALLS = frozenset(
    {"emit", "_json", "notify", "completed", "_show_error", "_notice", "setText", "showMessage"}
)
LOG_ARGUMENTS = 2


@dataclass(frozen=True)
class HelperPolicy:
    imports: Mapping[str, str]
    helpers: frozenset[str]


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""


def _qualified(node: ast.expr, imports: Mapping[str, str]) -> str:
    if isinstance(node, ast.Name):
        return imports.get(node.id, "")
    if isinstance(node, ast.Attribute):
        base = _qualified(node.value, imports)
        return base.replace(":", ".") + ":" + node.attr if base else ""
    return ""


def import_bindings(tree: ast.AST, module: str, *, package: bool = False) -> dict[str, str]:
    bindings = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bindings[alias.asname or alias.name.split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = module.split(".") if package else module.split(".")[:-1]
                base = ".".join([*parent[: len(parent) - node.level + 1], *([base] if base else [])])
            for alias in node.names:
                if alias.name != "*":
                    bindings[alias.asname or alias.name] = base + ":" + alias.name
    return bindings


def _body_nodes(nodes: Iterable[ast.AST]) -> Iterable[ast.AST]:
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield node
        yield from _body_nodes(ast.iter_child_nodes(node))


def _safe_value(
    node: ast.AST, assignments: dict[str, ast.expr], policy: HelperPolicy, seen: frozenset[str] = frozenset()
) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (str, int, bool, type(None)))
    if isinstance(node, ast.Name) and node.id in assignments and node.id not in seen:
        return _safe_value(assignments[node.id], assignments, policy, seen | {node.id})
    if isinstance(node, ast.IfExp):
        return _safe_value(node.body, assignments, policy, seen) and _safe_value(
            node.orelse, assignments, policy, seen
        )
    if isinstance(node, ast.Dict):
        return all(
            key is not None and _safe_value(key, assignments, policy, seen) for key in node.keys
        ) and all(_safe_value(value, assignments, policy, seen) for value in node.values)
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_safe_value(value, assignments, policy, seen) for value in node.elts)
    return isinstance(node, ast.Call) and _qualified(node.func, policy.imports) in policy.helpers


def _has_message(
    node: ast.AST, assignments: dict[str, ast.expr], policy: HelperPolicy, seen: frozenset[str] = frozenset()
) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and bool(node.value.strip())
    if isinstance(node, ast.Name) and node.id in assignments and node.id not in seen:
        return _has_message(assignments[node.id], assignments, policy, seen | {node.id})
    if isinstance(node, ast.IfExp):
        return _has_message(node.body, assignments, policy, seen) and _has_message(
            node.orelse, assignments, policy, seen
        )
    if isinstance(node, ast.Dict):
        return any(_has_message(value, assignments, policy, seen) for value in node.values)
    if isinstance(node, (ast.Tuple, ast.List)):
        return any(_has_message(value, assignments, policy, seen) for value in node.elts)
    return isinstance(node, ast.Call) and _qualified(node.func, policy.imports) in policy.helpers


def _assignments(nodes: Iterable[ast.AST]) -> dict[str, ast.expr]:
    return {
        target.id: node.value
        for node in nodes
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def _deferred_surface(handler: ast.ExceptHandler, boundary: Sequence[ast.stmt], policy: HelperPolicy) -> bool:
    values = _assignments(_body_nodes(handler.body))
    nodes = list(_body_nodes(boundary))
    calls = [node for node in nodes if isinstance(node, ast.Call)]
    published = any(_name(call.func) == "changed" for call in calls)
    saved_error = any(
        _name(call.func) in {"checkpoint_phone_job", "update"}
        and any(
            keyword.arg == "error"
            and _safe_value(keyword.value, values, policy)
            and _has_message(keyword.value, values, policy)
            for keyword in call.keywords
        )
        for call in calls
    )
    assigned_error = any(
        isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Attribute) and target.attr == "error" for target in node.targets)
        and _safe_value(node.value, values, policy)
        and _has_message(node.value, values, policy)
        for node in nodes
    )
    return published and (saved_error or assigned_error)


def boundary_contract(
    handler: ast.ExceptHandler, boundary: Sequence[ast.stmt], policy: HelperPolicy
) -> tuple[bool, bool]:
    nodes = list(_body_nodes(handler.body))
    assignments = _assignments(nodes)
    calls = [node for node in nodes if isinstance(node, ast.Call)]
    logged = any(
        _name(call.func) == "log_unexpected"
        and len(call.args) >= LOG_ARGUMENTS
        and isinstance(call.args[0], ast.Constant)
        and isinstance(call.args[0].value, str)
        and isinstance(call.args[1], ast.Name)
        and call.args[1].id == handler.name
        for call in calls
    )
    surfaced = any(
        _name(call.func) in SURFACE_CALLS
        and bool(call.args)
        and all(_safe_value(argument, assignments, policy) for argument in call.args)
        and any(_has_message(argument, assignments, policy) for argument in call.args)
        and all(_safe_value(keyword.value, assignments, policy) for keyword in call.keywords)
        for call in calls
    )
    surfaced = surfaced or any(
        isinstance(node, ast.Return)
        and node.value is not None
        and _safe_value(node.value, assignments, policy)
        and _has_message(node.value, assignments, policy)
        for node in nodes
    )
    return logged, surfaced or _deferred_surface(handler, boundary, policy)
