"""Measure cancellation of a real streaming local model request."""

import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.config import ROOT
from local_foundry.events import Cancellation
from local_foundry.ollama import Ollama


def main():
    api = Ollama("http://127.0.0.1:11435")
    cancel = Cancellation()
    ready = threading.Event()
    report = {"passed": False, "partial": "", "error": None}

    def work():
        try:
            for chunk in api.stream(
                "qwen3.5:4b",
                [
                    {
                        "role": "user",
                        "content": "Write a very long detailed numbered list of 500 software project ideas.",
                    }
                ],
                cancel,
            ):
                text = chunk.get("message", {}).get("content", "")
                report["partial"] += text
                if text:
                    ready.set()
        except Exception as exc:
            report["error"] = str(exc)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    if not ready.wait(90):
        cancel.stop()
        raise RuntimeError("No model token arrived within 90 seconds")
    started = time.perf_counter()
    cancel.stop()
    thread.join(timeout=10)
    report["stop_seconds"] = time.perf_counter() - started
    report["passed"] = not thread.is_alive() and bool(report["partial"]) and cancel.event.is_set()
    api.unload()
    report["models_after_unload"] = api.get("/api/ps")
    (ROOT / "artifacts/stop-diagnostic.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
