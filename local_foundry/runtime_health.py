"""Bounded local AI recovery, independent of the visible application window."""

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import httpx

from local_foundry.diagnostics import log_unexpected


class RuntimeHealth:
    def __init__(self, url: str, home: Path) -> None:
        self.url, self.home = url, home
        self._lock = threading.Lock()
        self._next_attempt = 0.0
        self._failures = 0
        self.process: subprocess.Popen | None = None

    def check(self, recover: bool = True) -> tuple[bool, str]:
        with self._lock:
            try:
                with httpx.Client(base_url=self.url, trust_env=False, timeout=2) as client:
                    result = client.get("/api/version")
                    result.raise_for_status()
                    payload = result.json()
                    if (
                        not isinstance(payload, dict)
                        or not isinstance(payload.get("version"), str)
                        or not payload["version"].strip()
                    ):
                        raise ValueError("Invalid local runtime response")
                self._failures = 0
                return True, "Local AI ready"
            except (httpx.HTTPError, ValueError) as error:
                log_unexpected("runtime.health", error)
            if not recover or time.monotonic() < self._next_attempt:
                return False, "Local AI unavailable · history and drafts are still available"
            self._failures += 1
            self._next_attempt = time.monotonic() + min(120, 5 * 2 ** min(self._failures - 1, 5))
            executable = shutil.which("ollama")
            if not executable:
                return False, "Ollama is missing · install it, then choose Retry local AI"
            if self.process is not None and self.process.poll() is None:
                return False, "Starting local AI · retrying automatically"
            environment = os.environ.copy()
            environment.update(
                OLLAMA_HOST=self.url.removeprefix("http://"),
                OLLAMA_NO_CLOUD="1",
                OLLAMA_MAX_LOADED_MODELS="1",
                OLLAMA_NUM_PARALLEL="1",
            )
            self.home.mkdir(parents=True, exist_ok=True)
            with (
                (self.home / "ollama-stdout.log").open("ab") as output,
                (self.home / "ollama-stderr.log").open("ab") as errors,
            ):
                self.process = subprocess.Popen(  # noqa: S603 -- Resolved local Ollama executable; no shell.
                    [executable, "serve"],
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=errors,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            return False, "Starting local AI · your chats are saved"
