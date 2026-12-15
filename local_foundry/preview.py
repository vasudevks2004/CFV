"""Opt-in Windows preview identity, established before the application imports its UI."""

import os
from pathlib import Path
from threading import Event

TITLE = "Naadan AI Preview"
APP_ID = "naadan.ai.Desktop.Preview"
_active = Event()


def active() -> bool:
    return _active.is_set()


def _local_data() -> Path:
    if os.name != "nt":
        raise OSError("The local desktop preview requires Windows.")
    import ctypes

    folder = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 28, None, 0, folder) != 0 or not folder.value:
        raise OSError("Windows could not locate the local application data folder.")
    return Path(folder.value).resolve()


def activate() -> None:
    """Use a stable per-user profile independent of the release or source data directory."""
    folder = _local_data() / TITLE / "Profile"
    if not folder.is_absolute() or folder.resolve() != folder:
        raise OSError("The preview profile must have its own local folder.")
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("foundry.sqlite3", "connections", "mobile", "projects", "backups"):
        item = folder / name
        if item.is_symlink() or item.is_junction():
            raise OSError("The preview profile cannot use redirected data.")
    os.environ["NAADAN_DATA_DIR"] = str(folder)
    os.environ["FOUNDRY_OLLAMA_URL"] = "http://127.0.0.1:11434"
    os.environ["OLLAMA_HOST"] = "127.0.0.1:11434"
    _active.set()
