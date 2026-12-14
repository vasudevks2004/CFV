"""Re-evaluate stored answers after correcting the arithmetic checker. No new model runs."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.benchmark import CODE_CASES, coding_answer, safe_expression
from local_foundry.config import ROOT


def main():
    folder = ROOT / "artifacts/diagnostic-benchmark"
    path = folder / "benchmark.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    original = folder / "benchmark-original-checker.json"
    if not original.exists():
        original.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for row in report["rows"]:
        if row["status"] != "measured":
            continue
        passed = 0
        for answer, (_, reference, pairs) in zip(row["coding_cases"], CODE_CASES, strict=True):
            try:
                answer["passed"] = all(
                    safe_expression(coding_answer(answer["answer"]), a, b) == safe_expression(reference, a, b)
                    for a, b in pairs
                )
            except Exception:
                answer["passed"] = False
            passed += answer["passed"]
        row["coding_success"] = passed / 10
    report["scoring_note"] = (
        "Stored raw answers re-evaluated with bounded literal powers and single code-fence support. "
        "No model reruns or new timing measurements."
    )
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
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
    with (folder / "benchmark.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["rows"])
    print((folder / "benchmark.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
