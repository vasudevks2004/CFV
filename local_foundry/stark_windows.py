"""Fixed Windows app launches, without an exposed shell."""

import os
import socket
import subprocess
import time
from pathlib import Path

_TARGETS = {"calculator": "calc.exe", "notepad": "notepad.exe"}


def interactive_stark() -> bool:
    if os.name != "nt" or socket.gethostname().casefold() != "stark":
        return False
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.WTSGetActiveConsoleSessionId.argtypes = ()
    kernel.WTSGetActiveConsoleSessionId.restype = wintypes.DWORD
    kernel.ProcessIdToSessionId.argtypes = (wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    kernel.ProcessIdToSessionId.restype = wintypes.BOOL
    session = wintypes.DWORD()
    if not kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
        return False
    if session.value != kernel.WTSGetActiveConsoleSessionId():
        return False
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    user.OpenInputDesktop.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = (wintypes.HANDLE,)
    user.CloseDesktop.restype = wintypes.BOOL
    user.GetUserObjectInformationW.argtypes = (
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
    )
    user.GetUserObjectInformationW.restype = wintypes.BOOL
    desktop = user.OpenInputDesktop(0, False, 1)
    if not desktop:
        return False
    try:
        name = ctypes.create_unicode_buffer(64)
        needed = wintypes.DWORD()
        found = user.GetUserObjectInformationW(desktop, 2, name, ctypes.sizeof(name), ctypes.byref(needed))
        return bool(found and name.value.casefold() == "default")
    finally:
        user.CloseDesktop(desktop)


def _window(pid: int) -> bool:
    import win32gui
    import win32process

    matching = []

    def inspect(handle, _):
        if win32gui.IsWindowVisible(handle) and win32process.GetWindowThreadProcessId(handle)[1] == pid:
            matching.append(handle)
        return True

    win32gui.EnumWindows(inspect, None)
    return bool(matching)


def launch_verified(app: str) -> None:
    import win32api

    if not interactive_stark() or app not in _TARGETS:
        raise OSError("App launch blocked")
    target = Path(win32api.GetSystemDirectory()) / _TARGETS[app]
    process = subprocess.Popen([str(target)], executable=str(target), shell=False)  # noqa: S603 - native system path and fixed filenames
    end = time.monotonic() + 2.0
    while time.monotonic() < end and interactive_stark():
        if _window(process.pid):
            return
        time.sleep(0.05)
    raise TimeoutError("Launch sent, but Windows did not confirm the app window")
