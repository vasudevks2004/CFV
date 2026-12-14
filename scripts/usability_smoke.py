"""Real local-model style checks. App contracts and answer quality are separate."""

import argparse
import ast
import json
import re
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from threading import Timer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_foundry.answer_preferences import finish_chat_answer, get_preferences, prepare_chat
from local_foundry.config import Config
from local_foundry.events import Cancellation
from local_foundry.launch_config import endpoint
from local_foundry.lesson_visuals import has_visual
from local_foundry.ollama import Ollama
from local_foundry.runtime_health import RuntimeHealth
from local_foundry.storage import Store
from local_foundry.teaching import build_chat_messages

EXPECTED_ARITHMETIC_ANSWER = 42


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("artifacts/usability-model-evaluation.json"))
    options = parser.parse_args()
    api = Ollama(endpoint())
    rows = []
    try:
        health = RuntimeHealth(endpoint(), Config().home)
        for _attempt in range(15):
            ready, message = health.check()
            if ready:
                break
            time.sleep(1)
        if not ready:
            raise RuntimeError(message)
        with (
            tempfile.TemporaryDirectory(prefix="naadan-preference-eval-") as temporary,
            closing(Store(Path(temporary) / "profile.sqlite3")) as store,
        ):
            course = store.conversation("Evaluation course")
            cases = [
                (course, "Teach me Django.", "framing"),
                (course, "Quick answer", "concise continuation"),
                (course, "What does Django render() return?", "remembered preference"),
                (
                    store.conversation("Code evaluation"),
                    "Explain a Python function with a parameter and return value. "
                    "Use a small complete double_number example and explain every line.",
                    "code lesson",
                ),
                (
                    store.conversation("Django comparison"),
                    "Explain Django render() vs redirect() with the smallest non-authentication examples. "
                    "Explain every line.",
                    "Django comparison",
                ),
                (
                    store.conversation("Strict output"),
                    "What is 19 + 23? Reply with only JSON containing one key named answer.",
                    "JSON-only",
                ),
            ]
            for cid, prompt, name in cases:
                store.message(cid, "user", prompt)
                history = [{"role": row["role"], "content": row["content"]} for row in store.messages(cid)]
                prepared = prepare_chat(store, cid, prompt, history)
                started = time.monotonic()
                if prepared["question"]:
                    raw = answer = prepared["question"]
                    model_called = False
                else:
                    cancel = Cancellation()
                    timer = Timer(90, cancel.stop)
                    timer.daemon = True
                    timer.start()
                    raw = ""
                    try:
                        messages = build_chat_messages(prepared["messages"], profile=prepared["profile"])
                        for part in api.stream(Config().model, messages, cancel, Config().context):
                            raw += part.get("message", {}).get("content", "")
                    finally:
                        timer.cancel()
                    answer = finish_chat_answer(
                        raw, prepared["effective_prompt"], messages, prepared["profile"]
                    )
                    model_called = True
                store.message(cid, "assistant", answer)
                python_blocks = re.findall(r"```python\s*\n(.*?)```", answer, re.S)
                syntax_valid = True
                for block in python_blocks:
                    try:
                        ast.parse(block)
                    except SyntaxError:
                        syntax_valid = False
                try:
                    structured = json.loads(answer.strip())
                    json_valid = (
                        isinstance(structured, dict)
                        and structured.get("answer") == EXPECTED_ARITHMETIC_ANSWER
                    )
                except ValueError:
                    json_valid = False
                checks = {
                    "nonempty": bool(answer.strip()),
                    "word_count": len(answer.split()),
                    "no_repeated_style_question": not model_called
                    or not re.search(
                        r"how would you like me to explain|which (?:answer )?style do you prefer|"
                        r"are you satisfied",
                        answer,
                        re.I,
                    ),
                    "python_examples_present": bool(python_blocks),
                    "python_syntax_valid": syntax_valid,
                    "valid_diagram": has_visual(answer),
                    "strict_json_answer_correct": json_valid,
                }
                row = {
                    "case": name,
                    "prompt": prompt,
                    "model_called": model_called,
                    "effective_prompt": prepared["effective_prompt"],
                    "preferences": get_preferences(store, cid),
                    "raw_answer": raw,
                    "delivered_answer": answer,
                    "checks": checks,
                    "seconds": round(time.monotonic() - started, 2),
                    "semantic_accuracy_requires_review": model_called,
                }
                rows.append(row)
                print(json.dumps({"case": name, "model_called": model_called, "checks": checks}), flush=True)
    finally:
        api.client.close()
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(
        json.dumps(
            {
                "kind": "real_local_model_preference_evaluation",
                "model": Config().model,
                "scope": (
                    "Controlled local prompts; syntax and style markers do not certify factual accuracy. "
                    "Generated code was not executed."
                ),
                "rows": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
