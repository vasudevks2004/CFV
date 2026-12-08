"""Windowless Windows entry point with a logged, visible startup failure path."""

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import TextIO
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent.parent
OFFLINE_ENVIRONMENT = {
    "OLLAMA_MAX_LOADED_MODELS": "1",
    "OLLAMA_NUM_PARALLEL": "1",
    "OLLAMA_NO_CLOUD": "1",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
}


def _show_error(message: str) -> None:
    """Work even when Qt cannot import, or pythonw has no standard streams."""
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, message, "naadan.ai", 0x10 | 0x10000)
    elif sys.__stderr__ is not None:
        print(message, file=sys.__stderr__)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self, req: object, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> None:
        return None


def _ollama_version(url: str) -> str:
    # A numeric loopback service must never use an inherited HTTP proxy.
    try:
        with build_opener(ProxyHandler({}), _NoRedirect()).open(f"{url}/api/version", timeout=2) as response:
            value = json.load(response).get("version")
    except HTTPError as exc:
        raise RuntimeError(f"The local Ollama service returned HTTP {exc.code}.") from exc
    if not isinstance(value, str) or not value:
        raise ValueError("The local Ollama service returned an invalid version.")
    return value


def _check_runtime(root: Path, output: TextIO) -> None:
    from local_foundry.launch_config import endpoint

    url = endpoint()
    os.environ["OLLAMA_HOST"] = url.removeprefix("http://")
    print(f"Checking local Ollama at {url}", file=output, flush=True)
    try:
        version = _ollama_version(url)
    except (OSError, URLError):
        ollama = shutil.which("ollama")
        if not ollama:
            raise RuntimeError("Ollama is not installed or available on PATH.") from None
        log_directory = root / "data"
        log_directory.mkdir(parents=True, exist_ok=True)
        with (
            (log_directory / "ollama-stdout.log").open("ab") as stdout,
            (log_directory / "ollama-stderr.log").open("ab") as stderr,
        ):
            process = subprocess.Popen(  # noqa: S603 -- Resolved local Ollama executable; no shell.
                [ollama, "serve"],
                cwd=root,
                env=os.environ.copy(),
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        deadline = time.monotonic() + 20
        while True:
            try:
                version = _ollama_version(url)
                break
            except (OSError, URLError):
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(
                        "Ollama did not start. Check data/ollama-stderr.log. No model was downloaded."
                    ) from None
                time.sleep(0.5)

    pin = root / "artifacts" / "benchmark" / "ollama-version.lock"
    if pin.exists():
        expected = pin.read_text(encoding="utf-8").strip()
        if version != expected:
            raise RuntimeError(
                f"Ollama {version} differs from benchmark-pinned {expected}. Rebenchmark before launch."
            )
    else:
        print("No offline benchmark has passed yet; this Ollama version is not pinned.", file=output)
    print(f"Local Ollama {version} at {url} is ready.", file=output, flush=True)


def main() -> int:
    from local_foundry.app_paths import data_home
    from local_foundry.data_recovery import RecoveryCancelled
    from local_foundry.desktop_lifecycle import ActivationUnconfirmed

    log_path = data_home() / "naadan-desktop.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        output = log_path.open("a", encoding="utf-8", buffering=1)
    except OSError:
        log_path = Path(tempfile.gettempdir()) / "naadan-desktop.log"
        try:
            output = log_path.open("a", encoding="utf-8", buffering=1)
        except OSError as exc:
            _show_error(f"naadan.ai could not open its startup log.\n\n{exc}")
            return 1

    with output, redirect_stdout(output), redirect_stderr(output):
        print(f"\n[{datetime.now().isoformat(timespec='seconds')}] Starting naadan.ai", flush=True)
        previous_hook = sys.excepthook

        def report_exception(
            kind: type[BaseException], value: BaseException, tb: TracebackType | None
        ) -> None:
            traceback.print_exception(kind, value, tb, file=output)
            output.flush()
            _show_error(f"naadan.ai encountered an error.\n\n{value}\n\nDetails: {log_path}")

        sys.excepthook = report_exception
        try:
            os.chdir(ROOT)
            os.environ.update(OFFLINE_ENVIRONMENT)
            if sys.platform == "win32":
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("naadan.ai.Desktop")
            # The shell must remain usable when the model engine is down.
            # RuntimeHealth starts/rechecks Ollama after the window has opened.
            from local_foundry.app import main as run_app

            try:
                run_app()
            except SystemExit as exc:
                if exc.code not in (None, 0):
                    raise RuntimeError(f"The application exited with code {exc.code}.") from exc
            return 0
        except ActivationUnconfirmed as exc:
            print(str(exc), file=output, flush=True)
            if "--background" not in sys.argv:
                _show_error(str(exc))
            return 2
        except RecoveryCancelled:
            return 0
        except Exception as exc:
            traceback.print_exc(file=output)
            output.flush()
            _show_error(f"naadan.ai could not start.\n\n{exc}\n\nDetails: {log_path}")
            return 1
        finally:
            sys.excepthook = previous_hook


if __name__ == "__main__":
    raise SystemExit(main())
