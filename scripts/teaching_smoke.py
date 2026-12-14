"""Record real local-model teaching examples; never execute generated examples."""

import argparse
import json
import re
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.config import Config
from local_foundry.events import Cancellation
from local_foundry.launch_config import endpoint
from local_foundry.ollama import Ollama
from local_foundry.teaching import build_chat_messages

MIN_LESSON_CHARACTERS = 250

CASES = [
    (
        "comparison",
        "Explain Django render() vs redirect() to me as a beginner preparing for a review. "
        "Use the smallest non-authentication example.",
    ),
    (
        "practical",
        "Teach me how a Python function with a parameter and a return value works. "
        "Use a small example I can practice and explain every line.",
    ),
    ("brief_control", "What is 19 + 23? Reply with only the number."),
]


def configured_model() -> str:
    config = Config()
    database = config.home / "foundry.sqlite3"
    if database.is_file():
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            row = connection.execute("SELECT value FROM settings WHERE key='model'").fetchone()
        if row:
            value = json.loads(row[0])
            if isinstance(value, str) and value:
                return value
    return config.model


def structural_checks(name: str, answer: str) -> dict[str, bool]:
    if name == "brief_control":
        return {"respects_only_number": answer.strip() == "42"}
    checks = {
        "nonempty_lesson": len(answer.strip()) >= MIN_LESSON_CHARACTERS,
        "fenced_code_example": bool(re.search(r"```(?:python|py)\s*\n", answer, re.I)),
        "review_answer": bool(re.search(r"review\s+answer", answer, re.I)),
        "practice_or_check": bool(
            re.search(r"practice|try\b|check.your.understanding|question", answer, re.I)
        ),
    }
    if name == "comparison":
        checks["comparison_table"] = bool(
            re.search(r"(?im)^\s*\|[^\n]*(?:render)[^\n]*\|[^\n]*(?:redirect)[^\n]*\|", answer)
        )
        checks["no_hardcoded_demo_password"] = not bool(re.search(r'password\s*=\s*[\'"]', answer, re.I))
    if name == "practical":
        checks["line_explanations"] = bool(
            re.search(
                r"line.by.line|each\s+line|what\s+it\s+does|why\s+(?:it|we)|\|\s*(?:code|line)\s*\|",
                answer,
                re.I,
            )
        )
        checks["expected_output_or_check"] = bool(
            re.search(r"expected|output|run\s+(?:it|this)|print\(", answer, re.I)
        )
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=None)
    parser.add_argument("--output", type=Path, default=Path("artifacts/teaching-model-smoke.json"))
    arguments = parser.parse_args()
    api = Ollama(endpoint())
    model = arguments.model or configured_model()
    rows = []
    try:
        available = {item["name"] for item in api.get("/api/tags")["models"]}
        if model not in available:
            raise RuntimeError("Choose an already downloaded local model. This check never downloads models.")
        for name, prompt in CASES:
            started = time.monotonic()
            first = None
            answer = ""
            error = ""
            try:
                messages = build_chat_messages([{"role": "user", "content": prompt}], "guided")
                for chunk in api.stream(model, messages, Cancellation(), 4096):
                    token = chunk.get("message", {}).get("content", "")
                    if token and first is None:
                        first = time.monotonic() - started
                    answer += token
            except Exception as failure:
                error = type(failure).__name__ + ": " + str(failure)[:400]
            checks = structural_checks(name, answer)
            rows.append(
                {
                    "case": name,
                    "prompt": prompt,
                    "output": answer,
                    "checks": checks,
                    "structural_passed": not error and all(checks.values()),
                    "error": error,
                    "seconds": time.monotonic() - started,
                    "first_token_seconds": first,
                }
            )
            print(
                json.dumps(
                    {
                        "case": name,
                        "structural_passed": rows[-1]["structural_passed"],
                        "seconds": rows[-1]["seconds"],
                    }
                ),
                flush=True,
            )
        report = {
            "kind": "real_local_model_teaching_smoke",
            "model": model,
            "style": "guided",
            "runtime": api.get("/api/version"),
            "rows": rows,
            "structural_passed": all(row["structural_passed"] for row in rows),
            "full_factual_accuracy_evaluated": False,
            "generated_code_executed": False,
        }
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"structural_passed": report["structural_passed"], "report": str(arguments.output)}))
        return 0 if report["structural_passed"] else 1
    finally:
        api.client.close()


if __name__ == "__main__":
    raise SystemExit(main())
