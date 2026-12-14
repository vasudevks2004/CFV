"""Create owned Windows shortcuts and retarget an existing owned login entry."""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

CSIDL_PROGRAMS = 2
LoginCommand = Callable[[str, Path, Path], str | None]


def _folder(identifier: int) -> Path:
    import ctypes

    buffer = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, identifier, None, 0, buffer) != 0:
        raise OSError("Windows could not locate the current user application shortcut folder.")
    folder = Path(buffer.value)
    if identifier == CSIDL_PROGRAMS:
        folder = folder / "naadan.ai"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _owned(shortcut: Any, root: Path, legacy_root: Path | None) -> bool:
    existing = Path(shortcut.TargetPath).resolve()
    owned = existing.is_relative_to(root / "releases")
    if legacy_root is not None:
        owned = owned or (
            existing == Path(legacy_root).resolve() / ".venv/Scripts/pythonw.exe"
            and shortcut.Arguments == "-m local_foundry.desktop"
        )
    return owned


def _identity(target: Path) -> None:
    from win32com.propsys import propsys, pscon
    from win32com.shell import shellcon

    properties = propsys.SHGetPropertyStoreFromParsingName(
        str(target), None, shellcon.GPS_READWRITE, propsys.IID_IPropertyStore
    )
    properties.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType("naadan.ai.Desktop"))
    properties.Commit()


def _write(shell: Any, target: Path, executable: Path, root: Path, legacy_root: Path | None) -> str:
    shortcut = shell.CreateShortcut(str(target))
    if target.exists() and not _owned(shortcut, root, legacy_root):
        raise ValueError("An unrelated naadan.ai shortcut exists. It was left unchanged.")
    shortcut.TargetPath = str(executable)
    shortcut.Arguments = ""
    shortcut.WorkingDirectory = str(executable.parent)
    shortcut.IconLocation = str(executable) + ",0"
    shortcut.Description = "naadan.ai — local AI workspace"
    shortcut.Save()
    _identity(target)
    return str(target)


def _retarget_login(executable: Path, root: Path, command: LoginCommand) -> None:
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        ) as login:
            current = winreg.QueryValueEx(login, "naadan.ai")[0]
            replacement = command(str(current), executable, root)
            if replacement:
                winreg.SetValueEx(login, "naadan.ai", 0, winreg.REG_SZ, replacement)
    except FileNotFoundError:
        logging.getLogger(__name__).debug("No existing owned login entry to retarget")


def create(executable: Path, root: Path, legacy_root: Path | None, command: LoginCommand) -> list[str]:
    import win32com.client

    shell = win32com.client.Dispatch("WScript.Shell")
    targets = []
    for identifier in (16, CSIDL_PROGRAMS):
        target = _folder(identifier) / "naadan.ai.lnk"
        targets.append(_write(shell, target, executable, root, legacy_root))
    _retarget_login(executable, root, command)
    return targets
