"""No shell. On Windows assign suspended processes to kill-on-close Job Objects."""

import os
import sys
import tempfile
import time
from pathlib import Path

from local_foundry.events import Cancellation

_WORKERS = frozenset({"local_foundry.browser_worker", "local_foundry.image_worker"})
_RUNTIME_HELP = (
    "This optional tool requires a separately configured Python/browser or image runtime. "
    "Choose python.exe for optional tools in Advanced settings and install the required dependencies."
)


def worker_command(module: str, *args: str) -> tuple[list[str], dict[str, str]]:
    """Select a fixed worker interpreter without a windowed application relay.

    Frozen GUI executables have no reliable stdout relay. The selected console
    Python runs directly inside run_process's existing supervised process tree.
    Its import path comes from trusted installed workers, never generated code.
    """
    if module not in _WORKERS:
        raise ValueError("Only the browser and image workers can use the optional runtime.")
    if not getattr(sys, "frozen", False):
        return [sys.executable, "-B", "-m", module, *args], {}
    runtime = Path(os.environ.get("NAADAN_TOOL_PYTHON", ""))
    try:
        valid = (
            runtime.is_absolute()
            and runtime.is_file()
            and runtime.resolve() != Path(sys.executable).resolve()
            and (os.name != "nt" or runtime.name.casefold() == "python.exe")
        )
    except OSError:
        valid = False
    if not valid:
        raise RuntimeError(_RUNTIME_HELP)
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "tool-runtime"
    worker = root / "local_foundry" / (module.rsplit(".", 1)[1] + ".py")
    if not worker.is_file():
        raise RuntimeError(
            _RUNTIME_HELP + " The installed worker files are missing; repair the desktop installation."
        )
    # -P prevents generated code from shadowing the trusted package. -B keeps
    # workers from adding unsigned bytecode caches to the installed release.
    return [str(runtime), "-B", "-P", "-m", module, *args], {"PYTHONPATH": str(root)}


def _environment(env: dict[str, str] | None) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(env or {})
    for name in list(environment):
        if name.startswith("GIT_"):
            del environment[name]
    environment["GIT_TERMINAL_PROMPT"] = "0"
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment.pop("GIT_EXTERNAL_DIFF", None)
    environment.pop("GIT_SSH_COMMAND", None)
    return environment


def run_process(
    argv: list[str], cwd: Path, cancel: Cancellation, timeout: float = 60, env: dict[str, str] | None = None
) -> dict:
    cancel.check()
    environment = _environment(env)
    started = time.monotonic()
    with tempfile.TemporaryFile() as output, Path(os.devnull).open("rb") as input_stream:
        if os.name == "nt":
            from local_foundry import process_windows

            code = process_windows.run(argv, cwd, cancel, timeout, environment, output, input_stream, started)
        else:
            from local_foundry import process_posix

            code = process_posix.run(argv, cwd, cancel, timeout, environment, output, started)
        output.seek(0)
        text = output.read(2**20).decode("utf-8", errors="replace")
        truncated = bool(output.read(1))
    return {
        "returncode": code,
        "output": text,
        "output_truncated": truncated,
        "seconds": time.monotonic() - started,
    }
