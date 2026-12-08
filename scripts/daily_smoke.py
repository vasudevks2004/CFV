"""Small real local-model daily-use check; not a full quality benchmark."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.config import Config
from local_foundry.events import Cancellation
from local_foundry.launch_config import endpoint
from local_foundry.ollama import Ollama

MIN_DRAFT_CHARACTERS = 50


def main():
    api = Ollama(endpoint())
    model = Config().model
    rows = []
    try:
        available = {item["name"] for item in api.get("/api/tags")["models"]}
        if model not in available:
            raise RuntimeError(
                "The configured local model is not downloaded. No model was downloaded by this check."
            )
        for name, prompt in [
            ("arithmetic", "What is 19 + 23? Reply with only the number."),
            (
                "draft",
                "Write a polite three-sentence email asking to reschedule a project meeting to tomorrow.",
            ),
        ]:
            started = time.monotonic()
            first = None
            text = ""
            metrics = {}
            for part in api.stream(model, [{"role": "user", "content": prompt}], Cancellation()):
                token = part.get("message", {}).get("content", "")
                if token and first is None:
                    first = time.monotonic() - started
                text += token
                if part.get("done"):
                    metrics = {key: part.get(key) for key in ("eval_count", "eval_duration", "load_duration")}
            passed = (
                text.strip() == "42"
                if name == "arithmetic"
                else len(text.strip()) >= MIN_DRAFT_CHARACTERS and "meeting" in text.lower()
            )
            rows.append(
                {
                    "case": name,
                    "prompt": prompt,
                    "output": text,
                    "passed": passed,
                    "seconds": time.monotonic() - started,
                    "first_token_seconds": first,
                    **metrics,
                }
            )
        schema = {
            "type": "object",
            "properties": {
                "steps": {"type": "array", "minItems": 3, "maxItems": 3, "items": {"type": "string"}}
            },
            "required": ["steps"],
            "additionalProperties": False,
        }
        started = time.monotonic()
        plan = api.structured(
            model,
            [{"role": "user", "content": "Plan three steps to prepare a weekly work review."}],
            schema,
            Cancellation(),
        )
        rows.append(
            {"case": "structured_plan", "output": plan, "passed": True, "seconds": time.monotonic() - started}
        )
        report = {
            "kind": "real_local_model_smoke",
            "model": model,
            "endpoint": api.url,
            "runtime": api.get("/api/version"),
            "residency": api.get("/api/ps"),
            "rows": rows,
            "passed": all(item["passed"] for item in rows),
            "full_quality_benchmark": False,
        }
        output = Path("artifacts/daily-model-smoke.json")
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {"passed": report["passed"], "cases": len(rows), "model": model, "report": str(output)}
            )
        )
        return 0 if report["passed"] else 1
    finally:
        api.client.close()


if __name__ == "__main__":
    raise SystemExit(main())
