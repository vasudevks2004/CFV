"""Complete the optional Gemma measurement after its explicit download finishes."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.benchmark import run
from local_foundry.config import ROOT

if __name__ == "__main__":
    report = run(
        ROOT / "artifacts/gemma-diagnostic",
        "http://127.0.0.1:11435",
        ["gemma4:e4b"],
        [2048, 4096, 8192, 16384, 32768],
        require_offline=False,
    )
    folder = ROOT / "artifacts/diagnostic-benchmark"
    path = folder / "benchmark.json"
    combined = json.loads(path.read_text(encoding="utf-8"))
    combined["rows"] = [
        report["rows"][0] if row["model"] == "gemma4:e4b" else row for row in combined["rows"]
    ]
    combined["supplement_note"] = "Gemma was downloaded and measured in the separate gemma-diagnostic report."
    path.write_text(json.dumps(combined, indent=2), encoding="utf-8")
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
        writer.writerows(combined["rows"])
    print((folder / "benchmark.csv").read_text(encoding="utf-8"))
