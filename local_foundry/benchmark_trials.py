"""Individual offline benchmark measurements with explicit expected failure types."""

from collections.abc import Callable

import httpx
from jsonschema import ValidationError

from local_foundry.events import Cancellation
from local_foundry.ollama import Ollama
from local_foundry.telemetry import PeakSampler

MEASUREMENT_ERRORS = (
    ValueError,
    RuntimeError,
    OSError,
    KeyError,
    IndexError,
    TypeError,
    httpx.HTTPError,
    ValidationError,
)


def _throughput(api: Ollama, model: str, cancel: Cancellation, row: dict) -> None:
    chunks = list(api.stream(model, [{"role": "user", "content": "Explain SQLite in 150 words."}], cancel))
    final = chunks[-1]
    row.update(
        load_seconds=final.get("load_duration", 0) / 1e9,
        tokens_per_second=final.get("eval_count", 0) / max(final.get("eval_duration", 1) / 1e9, 1e-9),
    )


def _contexts(api: Ollama, model: str, contexts: list[int], cancel: Cancellation, row: dict) -> None:
    row["contexts"] = []
    for context in contexts:
        api.unload()
        list(api.stream(model, [{"role": "user", "content": "Say ready."}], cancel, context))
        loaded = api.get("/api/ps")["models"]
        item: dict = next((entry for entry in loaded if entry["name"] == model), {})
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


def _tools(api: Ollama, model: str, cancel: Cancellation, row: dict) -> None:
    from local_foundry import benchmark

    successes = 0
    details = []
    for prompt, expected, path in benchmark.TOOL_CASES:
        try:
            answer = api.structured(
                model,
                [
                    {"role": "system", "content": "Return a tool request as JSON."},
                    {"role": "user", "content": prompt},
                ],
                benchmark.TOOL_SCHEMA,
                cancel,
            )
            passed = answer["tool"] == expected and answer["arguments"]["path"] == path
            if expected == "write_file":
                passed = passed and answer["arguments"].get("content") == "hello"
            successes += passed
            details.append({"prompt": prompt, "passed": passed, "answer": answer})
        except MEASUREMENT_ERRORS as error:
            details.append({"prompt": prompt, "passed": False, "error": str(error)})
    row["tool_success"] = successes / 20
    row["tool_cases"] = details


def _coding(api: Ollama, model: str, cancel: Cancellation, row: dict) -> None:
    from local_foundry import benchmark

    successes = 0
    row["coding_cases"] = []
    for prompt, reference, pairs in benchmark.CODE_CASES:
        text = "".join(
            chunk.get("message", {}).get("content", "")
            for chunk in api.stream(
                model,
                [
                    {
                        "role": "user",
                        "content": f"Return ONLY a Python expression in a,b to {prompt}. No fences.",
                    }
                ],
                cancel,
            )
        )
        try:
            passed = all(
                benchmark.safe_expression(benchmark.coding_answer(text), a, b)
                == benchmark.safe_expression(reference, a, b)
                for a, b in pairs
            )
        except (ArithmeticError, SyntaxError, ValueError, TypeError, RuntimeError):
            passed = False
        successes += passed
        row["coding_cases"].append({"prompt": prompt, "answer": text, "passed": passed})
    row["coding_success"] = successes / 10


def measure_row(
    api: Ollama, model: str, contexts: list[int], row: dict, sampler: Callable[[], PeakSampler]
) -> None:
    peaks = None
    try:
        cancel = Cancellation()
        api.unload()
        with sampler() as peaks:
            _throughput(api, model, cancel, row)
            _contexts(api, model, contexts, cancel, row)
            _tools(api, model, cancel, row)
            _coding(api, model, cancel, row)
        row.update(peaks.peaks)
        row["status"] = "measured"
    except MEASUREMENT_ERRORS as error:
        row.update(status="failed", error=str(error))
    finally:
        if peaks is not None:
            row.update(peaks.peaks)
        try:
            api.unload()
        except MEASUREMENT_ERRORS as error:
            row["unload_error"] = str(error)
