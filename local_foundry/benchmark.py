"""Offline-only benchmark. Never downloads models or claims an unmeasured winner."""

import argparse
import ast
import csv
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from local_foundry.config import CANDIDATES
from local_foundry.events import Cancellation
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


def safe_expression(source: str, a: int, b: int) -> int | float | bool:
    tree = ast.parse(source.strip(), mode="eval")
    allowed = (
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
    except Exception as exc:
        report["blocked"] = str(exc)
        (output / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    for model in models:
        row: dict = {"model": model, "status": "missing", "max_tested_gpu_context": None}
        report["rows"].append(row)
        installed = {item["name"] for item in api.get("/api/tags")["models"]}
        if model not in installed:
            continue
        peaks: PeakSampler | None = None
        try:
            cancel = Cancellation()
            api.unload()
            with PeakSampler() as peaks:
                chunks = list(
                    api.stream(model, [{"role": "user", "content": "Explain SQLite in 150 words."}], cancel)
                )
                final = chunks[-1]
                row.update(
                    load_seconds=final.get("load_duration", 0) / 1e9,
                    tokens_per_second=final.get("eval_count", 0)
                    / max(final.get("eval_duration", 1) / 1e9, 1e-9),
                )
                row["contexts"] = []
                for context in contexts:
                    api.unload()
                    list(api.stream(model, [{"role": "user", "content": "Say ready."}], cancel, context))
                    loaded = api.get("/api/ps")["models"]
                    item: dict = next((entry for entry in loaded if entry["name"] == model), {})
                    # Ollama reports model+KV residency. Compare resident size, not nominal VRAM capacity.
                    full = bool(item.get("size")) and item.get("size_vram", 0) >= item["size"]
                    actual = item.get("context_length")
                    row["contexts"].append(
                        {
                            "requested": context,
                            "actual": actual,
                            "fully_gpu": full,
                            "size": item.get("size"),
                            "size_vram": item.get("size_vram"),
                        }
                    )
                    if full and actual == context:
                        row["max_tested_gpu_context"] = context
                    else:
                        break
                successes = 0
                tool_details = []
                for prompt, expected, path in TOOL_CASES:
                    try:
                        answer = api.structured(
                            model,
                            [
                                {"role": "system", "content": "Return a tool request as JSON."},
                                {"role": "user", "content": prompt},
                            ],
                            TOOL_SCHEMA,
                            cancel,
                        )
                        passed = answer["tool"] == expected and answer["arguments"]["path"] == path
                        if expected == "write_file":
                            passed = passed and answer["arguments"].get("content") == "hello"
                        successes += passed
                        tool_details.append({"prompt": prompt, "passed": passed, "answer": answer})
                    except Exception as exc:
                        tool_details.append({"prompt": prompt, "passed": False, "error": str(exc)})
                row["tool_success"] = successes / 20
                row["tool_cases"] = tool_details
                coding = 0
                row["coding_cases"] = []
                for prompt, reference, pairs in CODE_CASES:
                    text = "".join(
                        chunk.get("message", {}).get("content", "")
                        for chunk in api.stream(
                            model,
                            [
                                {
                                    "role": "user",
                                    "content": (
                                        f"Return ONLY a Python expression in a,b to {prompt}. No fences."
                                    ),
                                }
                            ],
                            cancel,
                        )
                    )
                    try:
                        passed = all(
                            safe_expression(coding_answer(text), a, b) == safe_expression(reference, a, b)
                            for a, b in pairs
                        )
                    except Exception:
                        passed = False
                    coding += passed
                    row["coding_cases"].append({"prompt": prompt, "answer": text, "passed": passed})
                row["coding_success"] = coding / 10
            row.update(peaks.peaks)
            row["status"] = "measured"
        except Exception as exc:
            row.update(status="failed", error=str(exc))
        finally:
            if peaks is not None:
                row.update(peaks.peaks)
            try:
                api.unload()
            except Exception as exc:
                row["unload_error"] = str(exc)
        (output / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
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
    return report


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
