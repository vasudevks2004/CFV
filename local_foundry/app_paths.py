"""Per-user runtime data and non-destructive migration from the source folder."""

import ctypes
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


def data_home() -> Path:
    override = os.environ.get("NAADAN_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 28, None, 0, buffer) == 0:
            return Path(buffer.value) / "naadan.ai"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "naadan.ai"


def _copy_database(source: Path, candidate: Path) -> None:
    with (
        closing(sqlite3.connect((source / "foundry.sqlite3").as_uri() + "?mode=ro", uri=True)) as original,
        closing(sqlite3.connect(candidate)) as copied,
    ):
        original.backup(copied)
        if copied.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("The original chat database needs recovery. It was left unchanged.")
        tool_python = source.parent / ".venv/Scripts/python.exe"
        if tool_python.is_file():
            copied.execute(
                "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
                ("tool_python", json.dumps(str(tool_python))),
            )
        for key, folder in [("tool_home", source.parent), ("model_home", source.parent / "models")]:
            if folder.is_dir():
                copied.execute(
                    "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(str(folder)))
                )
            copied.commit()


def _copy_phone_identity(source: Path, destination: Path) -> None:
    identity = source / "mobile"
    if identity.is_dir():
        target = destination / "mobile"
        target.mkdir(exist_ok=True)
        for name in ("identity.dpapi", "cert.pem", "key.pem"):
            old, new = (identity / name, target / name)
            if old.is_file() and (not new.exists()):
                shutil.copy2(old, new)


def migrate_legacy(source: Path, destination: Path) -> bool:
    """Copy a consistent DB and protected identity; never delete original data."""
    source, destination = (source.resolve(), destination.resolve())
    if (
        source == destination
        or (destination / "foundry.sqlite3").exists()
        or (not (source / "foundry.sqlite3").is_file())
    ):
        return False
    destination.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix="migration-", suffix=".sqlite3", dir=destination)
    os.close(descriptor)
    candidate = Path(temporary)
    try:
        _copy_database(source, candidate)
        _copy_phone_identity(source, destination)
        candidate.replace(destination / "foundry.sqlite3")
        (destination / "migration.json").write_text(
            json.dumps({"version": 1, "source": str(source), "original_retained": True}), encoding="utf-8"
        )
        return True
    finally:
        candidate.unlink(missing_ok=True)
