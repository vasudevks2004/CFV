"""Model operations communicate through task events, never Qt objects."""

import json
from typing import cast
from uuid import uuid4

from local_foundry.answer_preferences import finish_chat_answer
from local_foundry.chat_metrics import positive_number
from local_foundry.config import Config
from local_foundry.events import State, Task
from local_foundry.ollama import Ollama
from local_foundry.work_tasks import WorkRunner

NANOSECONDS = 1e9


def run_work(api: Ollama, config: Config, prompt: str, task: Task) -> str:
    task.transition(State.WORKING, "Making a work plan")
    previous = ""

    def update_text(content: str) -> None:
        nonlocal previous
        task.emit("token", content[len(previous) :])
        previous = content

    identifier = str(uuid4())
    result = WorkRunner(api, config.model, config.context, config.project_root).run(
        prompt,
        task.cancel,
        identifier=identifier,
        progress=lambda steps: task.emit("work_plan", json.dumps(steps)),
        text=update_text,
    )
    task.emit("file", str(config.project_root / "work" / identifier / "result.md"))
    return result


def run_chat(api: Ollama, config: Config, prepared: dict, messages: list[dict], task: Task) -> str:
    if prepared["question"]:
        task.transition(State.WORKING, "Choosing how to explain")
        return cast(str, prepared["question"])
    task.transition(State.WORKING, "Streaming local model response")
    output = []
    for chunk in api.stream(config.model, messages, task.cancel, config.context):
        token = chunk.get("message", {}).get("content", "")
        if token:
            output.append(token)
            task.emit("token", token)
        if chunk.get("done"):
            task.emit("metrics", json.dumps({**_metrics(chunk), "model": config.model}))
    return finish_chat_answer("".join(output), prepared["effective_prompt"], messages, prepared["profile"])


def _metrics(chunk: dict) -> dict:
    duration = positive_number(chunk.get("eval_duration"))
    tokens = positive_number(chunk.get("eval_count"))
    seconds = duration / NANOSECONDS if duration is not None else None
    speed = positive_number(tokens / seconds) if tokens is not None and seconds else None
    return {"tokens": tokens, "seconds": seconds, "tokens_per_second": speed}
