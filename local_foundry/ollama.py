import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator, ValidationError

from local_foundry.events import Cancellation


class Ollama:
    def __init__(self, url: str = "http://127.0.0.1:11434") -> None:
        parsed = urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.path not in {"", "/"}:
            raise ValueError("Only the numeric loopback Ollama endpoint is permitted")
        self.url = url.rstrip("/")
        self.client = httpx.Client(base_url=self.url, trust_env=False, timeout=httpx.Timeout(300, connect=3))
        self.gpu_lock = Lock()

    def get(self, endpoint: str) -> dict:
        response = self.client.get(endpoint)
        response.raise_for_status()
        return response.json()

    def post(self, endpoint: str, payload: dict) -> dict:
        response = self.client.post(endpoint, json=payload)
        response.raise_for_status()
        return response.json()

    def unload(self, model: str | None = None) -> None:
        names = [model] if model else [item["name"] for item in self.get("/api/ps")["models"]]
        for name in names:
            self.post("/api/generate", {"model": name, "keep_alive": 0})

    def _select(self, model: str, cancel: Cancellation) -> None:
        cancel.check()
        for item in self.get("/api/ps")["models"]:
            if item["name"] != model:
                self.unload(item["name"])

    @contextmanager
    def lease(self, model: str | None, cancel: Cancellation):
        while not self.gpu_lock.acquire(timeout=0.1):
            cancel.check()
        try:
            cancel.check()
            if model:
                self._select(model, cancel)
            else:
                self.unload()
                deadline = time.monotonic() + 30
                while self.get("/api/ps")["models"]:
                    cancel.check()
                    if time.monotonic() > deadline:
                        raise RuntimeError("Ollama did not release the GPU; refusing to load an image model")
                    time.sleep(0.1)
            yield
        finally:
            self.gpu_lock.release()

    def stream(self, model: str, messages: list[dict], cancel: Cancellation,
               context: int = 4096, schema: dict | None = None) -> Iterator[dict]:
        with self.lease(model, cancel):
            payload: dict[str, Any] = {"model": model, "messages": messages, "stream": True,
                                      "options": {"num_ctx": context, "num_predict": 4096, "temperature": 0},
                                      "keep_alive": "5m"}
            if model.startswith(("qwen3.5", "gemma4")):
                payload["think"] = False
            if schema:
                payload["format"] = schema
            with self.client.stream("POST", "/api/chat", json=payload) as response:
                response.raise_for_status()
                cancel.add(response.close)
                try:
                    for line in response.iter_lines():
                        cancel.check()
                        if line:
                            yield json.loads(line)
                finally:
                    cancel.remove(response.close)

    def structured(self, model: str, messages: list[dict], schema: dict,
                   cancel: Cancellation, retries: int = 2, context: int = 4096) -> dict:
        history = list(messages)
        error = ""
        for _ in range(retries + 1):
            cancel.check()
            content = "".join(chunk.get("message", {}).get("content", "")
                              for chunk in self.stream(model, history, cancel, context, schema))
            try:
                result = json.loads(content)
                Draft202012Validator(schema).validate(result)
                return result
            except (ValueError, ValidationError) as exc:
                # The schema error is data; no response is ever evaluated as Python/shell.
                error = str(exc)[:1500]
                history.extend([{"role": "assistant", "content": content},
                                {"role": "user", "content": f"Invalid JSON response. Repair to schema. Error: {error}"}])
        raise ValueError(f"Structured response failed after {retries + 1} attempts: {error}")
