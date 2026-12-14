"""Host services used by the portable application logic. Native imports are lazy."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, cast

from local_foundry.events import Cancellation
from local_foundry.security import FolderPolicy, PolicyError

_MAX_CONTROLS = 500
_MAX_DEPTH = 12
_MAX_CONTROL_TEXT = 500


def is_windows() -> bool:
    return os.name == "nt"


def protect_account_data(data: bytes, description: str, entropy: bytes | None = None) -> bytes:
    """Encrypt for the current Windows account with DPAPI's UI-forbidden flag."""
    if not is_windows():
        raise ValueError("Windows account protection is unavailable.")
    import win32crypt

    return cast(bytes, win32crypt.CryptProtectData(data, description, entropy, None, None, 1))


def unprotect_account_data(data: bytes, entropy: bytes | None = None) -> bytes:
    if not is_windows():
        raise ValueError("Windows account protection is unavailable.")
    import win32crypt

    return cast(bytes, win32crypt.CryptUnprotectData(data, entropy, None, None, 1)[1])


@contextmanager
def named_mutex(name: str, timeout_ms: int) -> Iterator[bool]:
    """Report acquisition, then release the thread-owned mutex before closing its handle."""
    if not is_windows():
        raise OSError("Named Windows mutexes are unavailable.")
    import win32event

    handle = win32event.CreateMutex(None, False, name)
    acquired = False
    try:
        result = win32event.WaitForSingleObject(handle, timeout_ms)
        acquired = result in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED)
        yield acquired
    finally:
        try:
            if acquired:
                win32event.ReleaseMutex(handle)
        finally:
            handle.Close()


def read_ui_tree(policy: FolderPolicy, process_id: int) -> dict:
    """Inspect a bounded, read-only UIA tree after authorizing its process image."""
    import psutil

    executable = Path(psutil.Process(process_id).exe())
    try:
        policy.path(executable)
    except PolicyError as exc:
        raise PolicyError("UI Automation is restricted to allowlisted project executables") from exc
    if not is_windows():
        raise PolicyError("Read-only UI Automation is available only on Windows.")
    from pywinauto import Application

    app = Application(backend="uia").connect(process=process_id, timeout=5)
    stack = [(app.top_window().wrapper_object(), 0)]
    lines: list[str] = []
    while stack and len(lines) < _MAX_CONTROLS:
        control, depth = stack.pop()
        info = control.element_info
        label = control.window_text()[:_MAX_CONTROL_TEXT]
        lines.append("  " * depth + f"{info.control_type} [{info.automation_id}] {label}")
        if depth < _MAX_DEPTH:
            stack.extend((child, depth + 1) for child in reversed(control.children()))
    return {"untrusted": True, "tree": "\n".join(lines), "truncated": bool(stack)}


def run_child(
    argv: list[str],
    cwd: Path,
    cancel: Cancellation,
    timeout: float,
    environment: dict[str, str],
    output: IO[bytes],
    input_stream: IO[bytes],
    started: float,
) -> int:
    """Keep Windows Job Object supervision mandatory on Windows."""
    if is_windows():
        from local_foundry import process_windows

        return process_windows.run(argv, cwd, cancel, timeout, environment, output, input_stream, started)
    if os.name == "posix":
        from local_foundry import process_posix

        return process_posix.run(argv, cwd, cancel, timeout, environment, output, started)
    raise OSError("Supervised child processes are unavailable on this platform.")
