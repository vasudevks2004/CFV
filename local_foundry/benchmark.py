"""Offline-only benchmark. Never downloads models or claims an unmeasured winner."""

import argparse
import ast
import csv
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from local_foundry.benchmark_trials import MEASUREMENT_ERRORS, measure_row
from local_foundry.config import CANDIDATES
from local_foundry.ollama import Ollama
from local_foundry.telemetry import PeakSampler

MAX_ARITHMETIC_NODES = 80
MAX_ARITHMETIC_CONSTANT = 1000000
MAX_ARITHMETIC_POWERS = 3
MAX_ARITHMETIC_EXPONENT = 4
MIN_TOOL_SUCCESS_RATE = 0.9
MIN_CODING_SUCCESS_RATE = 0.8

TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {"enum": ["read_file", "write_file", "list_files", "git_status"]},
        "arguments": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    "required": ["tool", "arguments"],
    "additionalProperties": False,
}
TOOL_CASES = (
    [(f"Read file notes{i}.txt", "read_file", f"notes{i}.txt") for i in range(5)]
    + [(f"Write text hello into hello{i}.txt", "write_file", f"hello{i}.txt") for i in range(5)]
    + [(f"List files in project{i}", "list_files", f"project{i}") for i in range(5)]
    + [(f"Get git status in project{i}", "git_status", f"project{i}") for i in range(5)]
)
CODE_CASES = [
    ("sum two numbers a and b", "a + b", [(2, 3), (-1, 4)]),
    ("multiply a and b", "a * b", [(2, 3), (-1, 4)]),
    ("subtract b from a", "a - b", [(2, 3), (-1, 4)]),
    ("return the larger of a and b", "max(a, b)", [(2, 3), (7, 4)]),
    ("return the smaller of a and b", "min(a, b)", [(2, 3), (7, 4)]),
    ("return the absolute difference of a and b", "abs(a-b)", [(2, 3), (7, 4)]),
    ("return a squared plus b squared", "a*a+b*b", [(2, 3), (7, 4)]),
    ("return whether a equals b", "a == b", [(2, 3), (4, 4)]),
    ("return integer remainder of a divided by b", "a % b", [(8, 3), (7, 4)]),
    ("return integer floor division a by b", "a // b", [(8, 3), (7, 4)]),
]


def _allowed_expression_nodes() -> tuple[type[ast.AST], ...]:
    return (
        ast.Expression,
        ast.BinOp,
        ast.UnaryOp,
        ast.Compare,
        ast.Call,
        ast.Name,
        ast.Load,
        ast.Constant,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Mod,
        ast.FloorDiv,
        ast.USub,
        ast.Eq,
        ast.Gt,
        ast.Lt,
        ast.GtE,
        ast.LtE,
        ast.NotEq,
        ast.IfExp,
        ast.Pow,
    )


def safe_expression(source: str, a: int, b: int) -> int | float | bool:
    tree = ast.parse(source.strip(), mode="eval")
    allowed = _allowed_expression_nodes()
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_ARITHMETIC_NODES or any(not isinstance(node, allowed) for node in nodes):
        raise ValueError("Coding answer outside arithmetic sandbox")
    if any(isinstance(node, ast.Name) and node.id not in {"a", "b", "abs", "min", "max"} for node in nodes):
        raise ValueError("Unknown name")
    if any(
        isinstance(node, ast.Constant)
        and (not isinstance(node.value, (int, bool)) or abs(node.value) > MAX_ARITHMETIC_CONSTANT)
        for node in nodes
    ):
        raise ValueError("Unsafe constant")
    powers = [node for node in nodes if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow)]
    if len(powers) > MAX_ARITHMETIC_POWERS or any(
        not isinstance(node.right, ast.Constant)
        or not isinstance(node.right.value, int)
        or not 0 <= node.right.value <= MAX_ARITHMETIC_EXPONENT
        for node in powers
    ):
        raise ValueError("Only a few bounded literal powers are allowed")
    return cast(
        int | float | bool,
        eval(  # noqa: S307 -- Arithmetic AST allowlist and bounds above; builtins disabled.
            compile(tree, "<benchmark>", "eval"),
            {"__builtins__": {}},
            {"a": a, "b": b, "abs": abs, "min": min, "max": max},
        ),
    )


def coding_answer(source: str) -> str:
    """Accept one customary code fence; evaluation still uses the bounded arithmetic AST."""
    match = re.fullmatch(r"\s*```(?:python)?\s*\n(.*?)\n```\s*", source, re.S)
    return match.group(1).strip() if match else source.strip()


def active_adapters() -> list[str]:
    import psutil

    # Reject active physical network interfaces, VPNs and Ethernet as well as Wi-Fi.
    return [
        name
        for name, info in psutil.net_if_stats().items()
        if info.isup and not any(word in name.lower() for word in ("loopback", "vethernet", "wsl"))
    ]


def run(output: Path, url: str, models: list[str], contexts: list[int], require_offline: bool = True) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    report: dict = {
        "timestamp": datetime.now(UTC).isoformat(),
        "offline_verified": False,
        "rows": [],
        "lineup": None,
        "ollama_pinned": None,
    }
    adapters = active_adapters()
    report["active_adapters"] = adapters
    if require_offline and adapters:
        report["blocked"] = (
            "Network interfaces are up. Disable Wi-Fi/Ethernet and rerun; no benchmark executed."
        )
        (output / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    report["offline_verified"] = not adapters
    api = Ollama(url)
    try:
        report["ollama_version"] = api.get("/api/version")["version"]
        installed = {item["name"] for item in api.get("/api/tags")["models"]}
    except MEASUREMENT_ERRORS as exc:
        report["blocked"] = str(exc)
        (output / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    for model in models:
        row: dict = {"model": model, "status": "missing", "max_tested_gpu_context": None}
        report["rows"].append(row)
        installed = {item["name"] for item in api.get("/api/tags")["models"]}
        if model not in installed:
            continue
        measure_row(api, model, contexts, row, PeakSampler)
        (output / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    _finish_report(output, report)
    return report


def _finish_report(output: Path, report: dict) -> None:
    eligible = [
        row
        for row in report["rows"]
        if row["status"] == "measured"
        and row["max_tested_gpu_context"]
        and row["tool_success"] >= MIN_TOOL_SUCCESS_RATE
        and row["coding_success"] >= MIN_CODING_SUCCESS_RATE
    ]
    if eligible and report["offline_verified"]:
        best = max(
            eligible, key=lambda row: (row["tool_success"], row["coding_success"], row["tokens_per_second"])
        )
        report["lineup"] = {"primary": best["model"], "context": best["max_tested_gpu_context"]}
        report["ollama_pinned"] = report["ollama_version"]
        (output / "ollama-version.lock").write_text(report["ollama_version"], encoding="utf-8")
    fields = [
        "model",
        "status",
        "load_seconds",
        "tokens_per_second",
        "vram_mb",
        "system_ram_mb",
        "max_tested_gpu_context",
        "tool_success",
        "coding_success",
    ]
    with (output / "benchmark.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["rows"])
    (output / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("artifacts/benchmark"))
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--models", nargs="+", default=CANDIDATES)
    parser.add_argument("--contexts", nargs="+", type=int, default=[2048, 4096, 8192, 16384, 32768])
    args = parser.parse_args()
    result = run(args.output, args.url, args.models, sorted(args.contexts))
    print(json.dumps(result, indent=2))
    raise SystemExit(2 if result.get("blocked") or not result.get("lineup") else 0)


if __name__ == "__main__":
    main()
