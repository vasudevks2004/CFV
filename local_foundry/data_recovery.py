"""Explicit, resumable startup recovery without discarding a damaged profile."""

import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import cast
from uuid import uuid4

from local_foundry.storage import Store

MAX_RECOVERY_JOURNAL_BYTES = 16384


class RecoveryError(RuntimeError):
    pass


class RecoveryCancelled(RecoveryError):
    """The user chose to leave existing data untouched and close startup."""


def _digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def _journal(path: Path) -> Path:
    return path.with_name(path.name + ".recovery.json")


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _names(path: Path) -> tuple[str, str, str]:
    return path.name, path.name + "-wal", path.name + "-shm"


def _recovery_base(path: Path) -> Path:
    base = path.parent / "recovery"
    if base.is_symlink() or base.is_junction():
        raise RecoveryError("The recovery folder is redirected. Existing data was left untouched.")
    return base


def resume_pending_recovery(path: Path) -> Path | None:
    """Finish an already prepared swap before SQLite can create a new file."""
    path = Path(path).absolute()
    journal = _journal(path)
    if not journal.exists():
        return None
    try:
        record, folder = _prepared_record(path, journal)
        staged = folder / "restored.sqlite3"
        installed = not staged.exists() and path.is_file() and _digest(path) == record["sha256"]
        if not installed:
            if not staged.is_file() or staged.is_symlink() or _digest(staged) != record["sha256"]:
                raise RecoveryError(
                    "The staged recovery file is unavailable or changed. Existing files are retained."
                )
            Store.validate_backup(staged)
            _preserve_originals(path, folder, record)
            staged.replace(path)
        Store.validate_backup(path)
        record["phase"] = "complete"
        _write_json(journal, record)
        journal.replace(folder / "recovery.json")
        return folder
    except RecoveryError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RecoveryError(
            "Saved-chat recovery needs attention. Its journal and original files were retained; "
            "do not start an empty profile or delete them."
        ) from error


def recover_from_backup(path: Path, source: Path) -> Path:
    """Caller owns the profile and has no live Store/phone worker using it.

    A compatible migrated copy is fully staged before any damaged DB/WAL/SHM is
    moved. The original backup and failed files are retained. Repeating after a
    crash resumes the recorded transaction rather than creating an empty DB.
    """
    path, source = Path(path).absolute(), Path(source).absolute()
    if path.is_symlink() or path == source or (path.exists() and source.exists() and path.samefile(source)):
        raise RecoveryError(
            "Choose a separate backup. The current profile must stay untouched until recovery is ready."
        )
    if _journal(path).exists():
        recovered = resume_pending_recovery(path)
        assert recovered is not None  # noqa: S101 -- Recovery postcondition.
        return recovered
    Store.validate_backup(source)
    path.parent.mkdir(parents=True, exist_ok=True)
    base = _recovery_base(path)
    base.mkdir(exist_ok=True)
    folder = base / uuid4().hex
    folder.mkdir()
    staged = folder / "restored.sqlite3"
    _stage_backup(source, staged)
    originals = {
        name: _digest(path.parent / name) if (path.parent / name).is_file() else None for name in _names(path)
    }
    record = {
        "version": 1,
        "database": path.name,
        "folder": folder.name,
        "sha256": _digest(staged),
        "originals": originals,
        "phase": "prepared",
    }
    _write_json(_journal(path), record)
    result = resume_pending_recovery(path)
    assert result is not None  # noqa: S101 -- Recovery postcondition.
    return result


def _choose_backup(path: Path, error: Exception) -> Path | None:
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    if QApplication.instance() is None:
        raise RecoveryError(
            "Saved chats could not be opened. Start naadan.ai normally to choose a backup; "
            "your existing files were retained."
        ) from error
    dialog = QMessageBox(
        QMessageBox.Icon.Critical,
        "Recover saved chats",
        "naadan.ai could not read your saved chats. Your existing data will be retained. "
        "Choose a compatible backup to recover it, or cancel to close the app.",
    )
    choose = dialog.addButton("Choose backupâ€¦", QMessageBox.ButtonRole.AcceptRole)
    dialog.addButton(QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
    dialog.exec()
    if dialog.clickedButton() != choose:
        return None
    filename, _ = QFileDialog.getOpenFileName(
        None, "Choose saved-chat backup", str(path.parent / "backups"), "SQLite backups (*.sqlite3 *.db)"
    )
    return Path(filename) if filename else None


def _is_corruption(error: sqlite3.DatabaseError) -> bool:
    code = getattr(error, "sqlite_errorcode", None)
    if code is not None and code & 255 in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}:
        return True
    text = str(error).casefold()
    return any(message in text for message in ("not a database", "malformed", "integrity check"))


def open_store(path: Path) -> Store:
    """Healthy startup stays silent; corrupted data never becomes an empty DB."""
    path = Path(path).absolute()
    resume_pending_recovery(path)
    store = None
    try:
        if not path.exists() and any((path.parent / name).exists() for name in _names(path)[1:]):
            raise sqlite3.DatabaseError(
                "Saved chats failed their integrity check: only recovery sidecars remain."
            )
        store = Store(path)
        if store.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("Saved chats failed their integrity check.")
        return store
    except sqlite3.DatabaseError as error:
        if store is not None:
            store.close()
        if not _is_corruption(error):
            raise
        selected = _choose_backup(path, error)
        if selected is None:
            raise RecoveryCancelled(
                "Startup cancelled. Existing saved-chat files were left untouched."
            ) from error
        recover_from_backup(path, selected)
        return Store(path)


def _prepared_record(path: Path, journal: Path) -> tuple[dict, Path]:
    if journal.is_symlink() or journal.stat().st_size > MAX_RECOVERY_JOURNAL_BYTES:
        raise ValueError()
    record = json.loads(journal.read_text(encoding="utf-8"))
    if (
        not isinstance(record, dict)
        or record.get("version") != 1
        or record.get("database") != path.name
        or not isinstance(record.get("folder"), str)
        or not re.fullmatch(r"[0-9a-f]{32}", record["folder"])
        or not isinstance(record.get("sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
        or not isinstance(record.get("originals"), dict)
        or set(record["originals"]) != set(_names(path))
    ):
        raise ValueError()
    for expected in record["originals"].values():
        if expected is not None and (
            not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected)
        ):
            raise ValueError()
    base = _recovery_base(path)
    folder = base / cast(str, record["folder"])
    if (
        folder.is_symlink()
        or folder.is_junction()
        or folder.resolve().parent != base.resolve()
        or not folder.is_dir()
    ):
        raise ValueError()
    return record, folder


def _preserve_originals(path: Path, folder: Path, record: dict) -> None:
    for name, expected in record["originals"].items():
        original = path.parent / name
        preserved = folder / ("failed-" + name)
        if expected is None:
            if original.exists():
                raise RecoveryError(
                    "Profile files changed during recovery. Close other app copies before retrying."
                )
            continue
        if preserved.exists():
            if _digest(preserved) != expected or original.exists():
                raise RecoveryError("Recovery found conflicting profile files. Both copies were retained.")
        else:
            if not original.is_file() or original.is_symlink() or _digest(original) != expected:
                raise RecoveryError("A profile file changed during recovery. Existing files were retained.")
            original.replace(preserved)


def _stage_backup(source: Path, staged: Path) -> None:
    with (
        closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as backup,
        closing(sqlite3.connect(staged)) as target,
    ):
        backup.backup(target)
    recovered_store = Store(staged)
    try:
        recovered_store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        recovered_store.close()
    Store.validate_backup(staged)
    with staged.open("r+b") as stream:
        os.fsync(stream.fileno())
