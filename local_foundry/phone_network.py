"""Read-only checks and a narrowly scoped, administrator-run Wi-Fi repair."""

import ctypes
import ipaddress
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from local_foundry.diagnostics import log_unexpected
from local_foundry.windows_errors import WINDOWS_ERRORS

MIN_PHONE_PORT = 1024
MAX_TCP_PORT = 65535
REPAIR_ERRORS: tuple[type[Exception], ...] = (*WINDOWS_ERRORS, ValueError, ctypes.ArgumentError)


def runtime_program() -> str:
    if os.name == "nt":
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer)):
            return buffer.value
    return sys.executable


def _arguments(
    root: Path, address: str, port: int, action: str, output: Path | None = None, program: str | None = None
) -> list[str]:
    ip = ipaddress.IPv4Address(address)
    if (
        not isinstance(address, str)
        or not ip.is_private
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
        or type(port) is not int
        or not MIN_PHONE_PORT <= port <= MAX_TCP_PORT
        or action not in {"Inspect", "Repair"}
    ):
        raise ValueError("Choose the Wi-Fi connection of this laptop.")
    args = [
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(root / "scripts/phone-network.ps1"),
        "-Action",
        action,
        "-Program",
        program or runtime_program(),
        "-Address",
        address,
        "-Port",
        str(port),
    ]
    if output is not None:
        args.extend(["-OutputPath", str(output)])
    return args


def _result(text: str) -> dict:
    try:
        result = json.loads(text.strip().lstrip("\ufeff"))
        if isinstance(result, dict) and type(result.get("ok")) is bool:
            return result
    except (ValueError, TypeError) as exc:
        log_unexpected("phone.network_result", exc)
    return {
        "ok": False,
        "error": "Could not read the Windows connection check. Check your Wi-Fi and try again.",
    }


def inspect_network(root: Path, address: str, port: int, *, program: str | None = None) -> dict:
    args = _arguments(root, address, port, "Inspect", program=program)
    if ipaddress.IPv4Address(address).is_loopback:
        return {
            "ok": True,
            "blocked": False,
            "repair_needed": False,
            "local_only": True,
            "address": address,
            "port": port,
        }
    if os.name != "nt":
        return {"ok": True, "blocked": False, "repair_needed": False, "address": address, "port": port}
    executable = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if not executable:
        return {"ok": False, "error": "Windows connection checks are unavailable on this laptop."}
    try:
        result = subprocess.run(  # noqa: S603 -- Fixed Windows tools and argument arrays; no shell.
            [executable, *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "error": "Could not check Windows access. Check your Wi-Fi and try again."}
    parsed = _result(result.stdout)
    if result.returncode and parsed.get("ok"):
        return {"ok": False, "error": "Windows could not complete the connection check. Try again."}
    return parsed


def repair_network(root: Path, address: str, port: int, *, program: str | None = None) -> dict:
    if os.name != "nt":
        return {
            "ok": False,
            "error": "Use this computer's firewall settings to allow the local phone connection.",
        }
    import win32con
    from win32com.shell import shell, shellcon

    from local_foundry.config import Config

    folder = Config().home / "phone-network"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / (str(uuid4()) + "-result.json")
    executable = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if not executable:
        return {"ok": False, "error": "Windows PowerShell is unavailable."}
    args = _arguments(root, address, port, "Repair", output, program)
    try:
        process = shell.ShellExecuteEx(
            fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
            lpVerb="runas",
            lpFile=executable,
            lpParameters=subprocess.list2cmdline(args),
            nShow=win32con.SW_HIDE,
        )
    except REPAIR_ERRORS:
        return {
            "ok": False,
            "error": (
                "Windows permission was not granted. Phone access is still blocked. Try Fix connection again."
            ),
        }
    return _repair_result(process["hProcess"], output)


def _repair_result(handle: object, output: Path) -> dict:
    import win32api
    import win32event

    try:
        deadline = time.monotonic() + 180
        while win32event.WaitForSingleObject(handle, 500) == win32event.WAIT_TIMEOUT:
            if time.monotonic() > deadline:
                return {
                    "ok": False,
                    "error": (
                        "Windows repair is still waiting. Finish its administrator prompt, then check again."
                    ),
                }
        if output.exists():
            return _result(output.read_text(encoding="utf-8-sig"))
        return {"ok": False, "error": "Windows did not finish the connection repair. Try again."}
    except OSError:
        return {"ok": False, "error": "Could not read Windows' repair result. Check the connection again."}
    finally:
        win32api.CloseHandle(handle)
