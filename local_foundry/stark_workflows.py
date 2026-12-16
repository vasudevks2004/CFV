"""Two narrow STARK workflows. No model arguments reach a command interpreter."""

import os
import re
from contextlib import ExitStack, contextmanager
from pathlib import Path

from local_foundry.security import Approvals, FolderPolicy, PolicyError
from local_foundry.stark_windows import interactive_stark

GOOGLE_URL = "https://www.google.com/"
STARTER = (
    '<!doctype html>\n<html lang="en"><meta charset="utf-8">'
    '<title>Hello World</title><h1>Hello World</h1></html>\n'
)
_SLUG = re.compile(r"[a-z][a-z0-9-]{0,31}", re.ASCII)
_PROJECT = re.compile(r"create hello world project ([a-z][a-z0-9-]{0,31})", re.ASCII)


def project_slug(text: str) -> str | None:
    match = _PROJECT.fullmatch(text.strip().casefold())
    return match[1] if match else None


def project_target(parent: Path, slug: str) -> Path:
    if not _SLUG.fullmatch(slug) or not parent.is_absolute() or not parent.is_dir():
        raise PolicyError("Select a local parent folder and a simple project name.")
    if os.name == "nt" and (parent.drive.startswith("\\") or not parent.drive):
        raise PolicyError("Choose a local drive.")
    if any(
        item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction())
        for item in (parent, *parent.parents)
    ) or parent.resolve(strict=True) != parent:
        raise PolicyError("Linked parent folders are not allowed.")
    root = FolderPolicy([parent]).path(parent / slug)
    if root.exists():
        raise PolicyError("That project already exists. Nothing was overwritten.")
    return root


def create_project(approvals: Approvals, grant: str, parent: Path, slug: str, payload: dict) -> Path:
    target = project_target(parent, slug)
    if payload != project_details(target):
        raise PolicyError("The project target changed.")
    approvals.consume(grant, "stark.create_project", payload)
    if not interactive_stark():
        raise PolicyError("An unlocked interactive STARK session is required.")
    with ExitStack() as locks:
        for directory in (*reversed(parent.parents), parent):
            locks.enter_context(_pinned(directory))
        target = project_target(parent, slug)
        target.mkdir()
        locks.enter_context(_pinned(target))
        output = FolderPolicy([parent]).path(target / "index.html")
        with output.open("x", encoding="utf-8") as stream:
            stream.write(STARTER)
    return output


@contextmanager
def _pinned(directory: Path):
    """Prevent path substitutions on Windows while the destination is used."""
    if os.name != "nt":
        raise PolicyError("Project creation requires the Windows pilot.")
    import ntsecuritycon
    import pywintypes
    import win32con
    import win32file

    try:
        handle = win32file.CreateFile(
            str(directory), ntsecuritycon.FILE_READ_ATTRIBUTES,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
            None, win32con.OPEN_EXISTING,
            win32file.FILE_FLAG_BACKUP_SEMANTICS | win32file.FILE_FLAG_OPEN_REPARSE_POINT, None
        )
        try:
            attributes = win32file.GetFileInformationByHandle(handle)[0]
            if attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
                raise PolicyError("Linked project folders are not allowed.")
            yield
        finally:
            handle.Close()
    except pywintypes.error as error:
        raise OSError("Windows could not safely pin the project directory.") from error


def project_details(target: Path) -> dict:
    return {"device": "STARK", "project": str(target), "file": str(target / "index.html")}


def google_details() -> dict:
    return {"device": "STARK", "url": GOOGLE_URL}


def open_google(approvals: Approvals, grant: str) -> None:
    approvals.consume(grant, "stark.open_google", google_details())
    if not interactive_stark():
        raise PolicyError("An unlocked interactive STARK session is required.")
    os.startfile(GOOGLE_URL)  # noqa: S606 - fixed HTTPS URL, no model input
