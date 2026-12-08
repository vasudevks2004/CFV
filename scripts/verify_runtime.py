"""Honest laptop acceptance report. Diagnostic runs never count as Wi-Fi-off certification."""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.benchmark import active_adapters
from local_foundry.benchmark import run as benchmark
from local_foundry.config import CANDIDATES, ROOT, Config
from local_foundry.events import Cancellation, Task
from local_foundry.images import generate
from local_foundry.ollama import Ollama
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.storage import Store
from local_foundry.telemetry import PeakSampler, sample
from local_foundry.workflow import PortfolioWorkflow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--coder", default="qwen2.5-coder:7b")
    parser.add_argument(
        "--diagnostic", action="store_true", help="Allow Wi-Fi up, clearly labeled as non-offline"
    )
    parser.add_argument("--portfolio", action="store_true")
    parser.add_argument("--image", choices=["sd-turbo", "flux-klein-4bit", "z-image-turbo"])
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/runtime-verification.json")
    args = parser.parse_args()
    adapters = active_adapters()
    report: dict = {
        "timestamp": datetime.now(UTC).isoformat(),
        "offline_verified": not adapters,
        "diagnostic": args.diagnostic,
        "active_adapters": adapters,
        "hardware": sample(),
        "checks": {},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    def record(name, operation):
        started = time.monotonic()
        try:
            result = operation()
            report["checks"][name] = {
                "passed": not isinstance(result, dict) or result.get("passed", True),
                "result": result,
                "seconds": time.monotonic() - started,
            }
        except Exception as exc:
            report["checks"][name] = {
                "passed": False,
                "error": str(exc),
                "seconds": time.monotonic() - started,
            }
        save()
        print(name + ": " + json.dumps(report["checks"][name], default=str), flush=True)

    if adapters and not args.diagnostic:
        report["blocked"] = "Turn off Wi-Fi and Ethernet for offline acceptance. No tests run."
        save()
        print(json.dumps(report, indent=2))
        return 2
    config = Config(
        home=ROOT / "data/verification",
        project_root=ROOT / "projects",
        ollama_url=args.url,
        model=args.model,
        coder=args.coder,
    )
    config.prepare()
    api = Ollama(args.url)
    store = Store(config.home / f"verify-{time.time_ns()}.sqlite")
    policy = FolderPolicy([config.project_root])
    workflow = PortfolioWorkflow(config, api, store)
    record("ollama_version", lambda: api.get("/api/version"))
    record("installed_models", lambda: api.get("/api/tags"))

    def chat():
        api.unload()
        with PeakSampler() as peaks:
            chunks = list(
                api.stream(
                    config.model,
                    [{"role": "user", "content": "In 60 words, explain why local-first software is useful."}],
                    Cancellation(),
                )
            )
        final = chunks[-1]
        return {
            "text": "".join(item.get("message", {}).get("content", "") for item in chunks),
            "load_seconds": final.get("load_duration", 0) / 1e9,
            "tokens_per_second": final.get("eval_count", 0) / max(final.get("eval_duration", 1) / 1e9, 1e-9),
            "peaks": peaks.peaks,
            "residency": api.get("/api/ps"),
        }

    record("chat", chat)

    def memory():
        approvals = Approvals()
        text = "Verification memory: prefer local tools"
        item = store.remember(text, approvals, approvals.issue("memory_write", {"content": text, "id": None}))
        viewed = store.rows("SELECT * FROM memories")
        store.forget(item, approvals, approvals.issue("memory_delete", {"id": item}))
        # Smoke-check assertion, not an application authorization decision.
        assert viewed and not store.rows("SELECT * FROM memories")  # noqa: S101
        return {"added_and_viewed": viewed, "remaining": store.rows("SELECT * FROM memories")}

    record("memory_add_view_delete", memory)
    if args.portfolio:
        task = Task(lambda event: print(json.dumps(event), flush=True))

        def portfolio():
            with PeakSampler() as peaks:
                result = workflow.run(
                    "Build a concise portfolio for a placeholder software engineer named Alex. "
                    "Include projects, about, contact, and a working theme toggle. "
                    "Three small files, no remote resources. "
                    "Use valid HTML including button type, and JavaScript null guards.",
                    config.project_root / f"verified-portfolio-{time.time_ns()}",
                    task,
                )
            result["peaks"] = peaks.peaks
            return result

        record("portfolio_real_model", portfolio)
    if args.image:

        def image():
            with PeakSampler() as peaks:
                result = generate(
                    api,
                    policy,
                    "A small green robot in a quiet studio, illustration",
                    config.project_root / "images" / f"verified-{args.image}-{time.time_ns()}.png",
                    Cancellation(),
                    args.image,
                )
            result["peaks"] = peaks.peaks
            return result

        record("image_" + args.image, image)
    if args.benchmark:
        record(
            "candidate_benchmark",
            lambda: benchmark(
                args.output.parent / "diagnostic-benchmark",
                args.url,
                CANDIDATES,
                [2048, 4096, 8192, 16384, 32768],
                require_offline=not args.diagnostic,
            ),
        )
    workflow.close_preview()
    # Resolve the fixture method when the callback executes, preserving late binding.
    record("unload", lambda: api.unload())  # noqa: PLW0108
    store.close()
    api.client.close()
    save()
    return 0 if all(check["passed"] for check in report["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
