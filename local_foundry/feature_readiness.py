"""Bounded local readiness checks. Call from a worker, never the GUI thread.

These checks do not load a model or alter model selection. The browser proof
executes a fixed installed worker and inert built-in HTML, never generated code.
"""

import json
import os
import re
import shutil
import sys
import time
from copy import deepcopy
from pathlib import Path
from threading import Lock

import httpx

from local_foundry.config import ROOT, Config
from local_foundry.diagnostics import log_unexpected
from local_foundry.events import Cancellation, Cancelled
from local_foundry.ollama import Ollama
from local_foundry.processes import run_process, worker_command
from local_foundry.webcheck import lint_commands

MIN_MODEL_BYTES = 100000000
READINESS_CACHE_SECONDS = 30

_MESSAGES = {
    "connection": (
        "The local AI connection is unavailable. Retry the connection before building.",
        "retry_connection",
    ),
    "model": ("A selected local model is not installed. Choose a downloaded model in Settings.", "settings"),
    "node": ("Website checks need Node.js. Set up website tools, then retry checks.", "setup_tools"),
    "validators": (
        "Website validation tools are unavailable. Set up website tools, then retry checks.",
        "setup_tools",
    ),
    "browser": (
        "The local browser tools are unavailable. Set up website tools, then retry checks.",
        "setup_tools",
    ),
    "worker": (
        "The website checking worker did not return a valid result. Retry checks; your files are kept.",
        "retry_checks",
    ),
    "storage": (
        "Website files could not be saved. Check free space and folder access, then retry checks.",
        "retry_checks",
    ),
    "memory": (
        "Local AI could not load because memory is full. Free model memory or close other heavy tasks, "
        "then retry. Your request and saved versions are kept.",
        "retry_connection",
    ),
}
_CACHE: dict[tuple, tuple[float, dict]] = {}
_CACHE_LOCK = Lock()


class InfrastructureError(RuntimeError):
    """A safe public explanation plus diagnostics for private local records."""

    def __init__(self, code: str, diagnostic: object = "") -> None:
        self.code = code if code in _MESSAGES else "worker"
        self.user_message, self.action = _MESSAGES[self.code]
        self.diagnostic = str(diagnostic)[:6000]
        super().__init__(self.user_message)

    def private_message(self) -> str:
        return self.user_message + ("\nDiagnostic: " + self.diagnostic if self.diagnostic else "")


def safe_infrastructure_message(error: str) -> str | None:
    return next((message for message, _ in _MESSAGES.values() if error.startswith(message)), None)


def model_failure(error: Exception) -> InfrastructureError | None:
    """Classify trusted model-client failures separately from generated content."""
    message = str(error)
    if isinstance(error, httpx.HTTPError) or (
        isinstance(error, RuntimeError) and message.startswith("Ollama HTTP ")
    ):
        memory = any(
            marker in message.lower()
            for marker in ("out of memory", "failed to allocate", "unable to allocate", "cudamalloc")
        )
        return InfrastructureError("memory" if memory else "connection", message)
    return None


def _entry(ready: bool, message: str, action: str = "", *, diagnostic: str = "") -> dict:
    return {"ready": ready, "message": message, "action": action, "diagnostic": diagnostic[:6000]}


def model_readiness(config: Config, api: Ollama, cancel: Cancellation) -> tuple[dict, dict]:
    cancel.check()
    try:
        models = api.get("/api/tags")["models"]
        if not isinstance(models, list):
            raise ValueError("Invalid local model inventory")
    except Cancelled:
        raise
    except (httpx.HTTPError, OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        log_unexpected("readiness.model_inventory", exc)
        cancel.check()
        failure = InfrastructureError("connection", exc)
        entry = _entry(False, str(failure), failure.action, diagnostic=failure.diagnostic)
        return entry, deepcopy(entry)
    cancel.check()

    def available(name: str) -> bool:
        return any(
            isinstance(item, dict)
            and item.get("name") == name
            and not item.get("remote_model")
            and not item.get("remote_host")
            and "cloud" not in name.lower()
            and type(item.get("size")) is int
            and item["size"] >= MIN_MODEL_BYTES
            and isinstance(item.get("digest"), str)
            and re.fullmatch(r"[0-9a-f]{64}", item["digest"])
            for item in models
        )

    chat_ok = available(config.model)
    coder_ok = available(config.coder)
    failure = InfrastructureError("model")
    chat = _entry(
        chat_ok,
        "Chat is ready." if chat_ok else str(failure),
        "" if chat_ok else failure.action,
        diagnostic="" if chat_ok else f"Missing local planner/chat model: {config.model}",
    )
    missing = [name for name, ready in [(config.model, chat_ok), (config.coder, coder_ok)] if not ready]
    generation = _entry(
        chat_ok and coder_ok,
        "Website generation is ready." if not missing else str(failure),
        "" if not missing else failure.action,
        diagnostic="" if not missing else "Missing local models: " + ", ".join(dict.fromkeys(missing)),
    )
    return chat, generation


def require_models(config: Config, api: Ollama, cancel: Cancellation) -> None:
    _, generation = model_readiness(config, api, cancel)
    if not generation["ready"]:
        code = "connection" if generation["action"] == "retry_connection" else "model"
        raise InfrastructureError(code, generation["diagnostic"])


def _tool_key() -> tuple:
    root = Path(os.environ.get("NAADAN_TOOL_HOME", str(ROOT)))
    python = os.environ.get("NAADAN_TOOL_PYTHON", sys.executable)
    paths = [
        root / "web-tools/source-guard.cjs",
        root / "node_modules/typescript/bin/tsc",
        root / "node_modules/html-validate/bin/html-validate.mjs",
        root / "node_modules/stylelint/bin/stylelint.mjs",
        Path(python),
    ]
    signatures: list[tuple[str, int | None, int | None]] = []
    for path in paths:
        try:
            stat = path.stat()
            signatures.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            signatures.append((str(path), None, None))
    return (shutil.which("node"), str(getattr(sys, "_MEIPASS", "")), tuple(signatures))


def require_tools(cancel: Cancellation, *, force: bool = False) -> dict:
    """Prove Node and the real worker/browser work; successes cache for 30s."""
    cancel.check()
    key = _tool_key()
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if not force and cached is not None and time.monotonic() - cached[0] < READINESS_CACHE_SECONDS:
            return deepcopy(cached[1])
    node = shutil.which("node")
    if not node:
        raise InfrastructureError("node", "node was not found on PATH")
    commands = lint_commands(ROOT)
    needed = [Path(commands[name][1]) for name in ("js_policy", "js_types", "html_lint", "css_lint")]
    root = Path(os.environ.get("NAADAN_TOOL_HOME", str(ROOT)))
    needed += [root / "web-tools/htmlvalidate.json", root / "web-tools/stylelint.json"]
    missing = [str(path) for path in needed if not path.is_file()]
    if missing:
        raise InfrastructureError("validators", "Missing files: " + ", ".join(missing))
    try:
        result = run_process([node, "--version"], ROOT, cancel, timeout=5)
        if result.get("returncode") != 0 or not re.fullmatch(r"v\d+\.\d+\.\d+\s*", result.get("output", "")):
            raise InfrastructureError("node", result)
        command, environment = worker_command("local_foundry.browser_worker", "--probe")
        result = run_process(command, ROOT, cancel, timeout=15, env=environment)
        try:
            report = json.loads(result["output"].strip().splitlines()[-1])
        except (ValueError, IndexError, KeyError, TypeError):
            raise InfrastructureError("worker", result) from None
        if not isinstance(report, dict) or report.get("passed") is not True or result.get("returncode") != 0:
            raise InfrastructureError("browser", report)
        if report.get("probe") != "browser-ready":
            raise InfrastructureError("worker", "Browser probe receipt was missing")
    except Cancelled:
        raise
    except InfrastructureError:
        raise
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        raise InfrastructureError("browser", exc) from exc
    cancel.check()
    entry = _entry(True, "Website checks and browser preview are ready.")
    with _CACHE_LOCK:
        _CACHE.clear()  # Keep the cache bounded across settings/runtime changes.
        _CACHE[key] = (time.monotonic(), entry)
    return deepcopy(entry)


def check_readiness(
    config: Config, api: Ollama, cancel: Cancellation | None = None, *, force: bool = False
) -> dict:
    """Read-only snapshot for desktop workers; diagnostics are local-only data."""
    cancel = cancel or Cancellation()
    chat, generation = model_readiness(config, api, cancel)
    try:
        tools = require_tools(cancel, force=force)
    except InfrastructureError as exc:
        tools = _entry(False, str(exc), exc.action, diagnostic=exc.diagnostic)
    return {"chat": chat, "website_generation": generation, "website_tools": tools, "checked_at": time.time()}
