"""Opt-in dispatch to the installed Windows Antigravity IDE; no shell or agent calls."""

import hashlib
import os
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path

from local_foundry import preview
from local_foundry.security import Approvals, PolicyError
from local_foundry.stark_windows import interactive_stark
from local_foundry.stark_workflows import _pinned

ACTION = "stark.open_editor"
_APP = "Antigravity IDE.exe"
_MAX_EDITOR_BYTES = 350 * 1024 * 1024


def _local_path(path: Path) -> Path:
    if not path.is_absolute() or (os.name == "nt" and path.drive.startswith("\\")):
        raise PolicyError("Choose a folder on a local drive.")
    if any(item.is_symlink() or item.is_junction() for item in (path, *path.parents)):
        raise PolicyError("Linked paths aren't supported for this action.")
    if path.resolve(strict=True) != path:
        raise PolicyError("Choose the folder's original local path.")
    return path


def installed_ide() -> Path:
    path = _local_path(preview._local_data() / "Programs" / "Antigravity IDE" / _APP)
    if not path.is_file() or not 0 < path.stat().st_size <= _MAX_EDITOR_BYTES:
        raise PolicyError("The installed Antigravity IDE could not be verified. Open it manually.")
    return path


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def approve_details(folder: Path) -> dict[str, str]:
    folder = _local_path(folder)
    if not folder.is_dir():
        raise PolicyError("Choose an existing project folder.")
    app = installed_ide()
    return {"device": "STARK", "folder": str(folder), "app": str(app), "sha256": _digest(app)}


@contextmanager
def _pinned_exe(path: Path):
    import ntsecuritycon
    import pywintypes
    import win32con
    import win32file

    try:
        handle = win32file.CreateFile(
            str(path),
            ntsecuritycon.FILE_READ_ATTRIBUTES,
            win32con.FILE_SHARE_READ,
            None,
            win32con.OPEN_EXISTING,
            win32file.FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        try:
            attributes = win32file.GetFileInformationByHandle(handle)[0]
            if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
                raise PolicyError("The selected editor is a redirected file.")
            yield
        finally:
            handle.Close()
    except pywintypes.error as error:
        raise OSError("Windows could not verify the selected editor file.") from error


def launch(approvals: Approvals, token: str, folder: Path, expected: dict[str, str]) -> None:
    approvals.consume(token, ACTION, expected)
    if not interactive_stark():
        raise PolicyError("Open the editor from an unlocked STARK session.")
    app = installed_ide()
    folder = _local_path(folder)
    with ExitStack() as stack:
        for directory in dict.fromkeys((*reversed(app.parents), *reversed(folder.parents), folder)):
            stack.enter_context(_pinned(directory))
        stack.enter_context(_pinned_exe(app))
        if expected != approve_details(folder):
            raise PolicyError("The editor or project folder changed; request fresh approval.")
        if not interactive_stark():
            raise PolicyError("STARK is no longer unlocked.")
        # Use the checked desktop executable and one absolute folder; never pass a shell or user flags.
        subprocess.Popen(  # noqa: S603
            [str(app), "--new-window", str(folder)],
            executable=str(app),
            cwd=str(app.parent),
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
