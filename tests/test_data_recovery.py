"""Recovery checks use disposable databases, never the user's active profile."""

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from local_foundry import data_recovery
from local_foundry.data_recovery import RecoveryCancelled, RecoveryError, open_store, recover_from_backup
from local_foundry.storage import Store


def backup_file(folder: Path) -> tuple[Path, int]:
    source = Store(folder / "source.sqlite3")
    try:
        conversation = source.conversation("Recovered conversation")
        source.message(conversation, "user", "Preserve this question")
        source.save_draft("desktop", "Preserve this draft", conversation, "Chat")
        return source.backup(folder / "good.sqlite3"), conversation
    finally:
        source.close()


def broken_profile(folder: Path) -> tuple[Path, dict]:
    path = folder / "profile" / "foundry.sqlite3"
    path.parent.mkdir()
    originals = {
        path.name: b"broken main database",
        path.name + "-wal": b"broken WAL bytes",
        path.name + "-shm": b"broken SHM bytes",
    }
    for name, content in originals.items():
        (path.parent / name).write_bytes(content)
    return path, originals


def test_healthy_open_has_no_recovery_dialog(tmp_path, monkeypatch):
    monkeypatch.setattr(
        data_recovery, "_choose_backup", lambda *args: pytest.fail("Healthy startup must stay silent")
    )
    store = open_store(tmp_path / "new.sqlite3")
    try:
        assert store.rows("SELECT * FROM conversations") == []
    finally:
        store.close()


def test_recover_preserves_failed_db_wal_shm_and_original_backup(tmp_path):
    backup, conversation = backup_file(tmp_path)
    source_hash = hashlib.sha256(backup.read_bytes()).hexdigest()
    path, originals = broken_profile(tmp_path)
    retained = recover_from_backup(path, backup)
    for name, content in originals.items():
        assert (retained / ("failed-" + name)).read_bytes() == content
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == source_hash
    assert not data_recovery._journal(path).exists()
    assert json.loads((retained / "recovery.json").read_text())["phase"] == "complete"
    store = open_store(path)
    try:
        assert store.messages(conversation)[0]["content"] == "Preserve this question"
        assert store.load_draft("desktop")["text"] == "Preserve this draft"
    finally:
        store.close()


@pytest.mark.parametrize(
    "destination", ["failed-foundry.sqlite3", "failed-foundry.sqlite3-wal", "foundry.sqlite3"]
)
def test_interrupted_swap_resumes_before_sqlite_can_create_an_empty_profile(
    tmp_path, monkeypatch, destination
):
    backup, conversation = backup_file(tmp_path)
    path, originals = broken_profile(tmp_path)
    actual_replace = data_recovery.os.replace
    interrupted = False

    def power_cut(source, target):
        nonlocal interrupted
        actual_replace(source, target)
        if not interrupted and Path(target).name == destination:
            interrupted = True
            raise SystemExit("simulated process loss immediately after atomic rename")

    monkeypatch.setattr(data_recovery.os, "replace", power_cut)
    with pytest.raises(SystemExit):
        recover_from_backup(path, backup)
    assert data_recovery._journal(path).exists()
    monkeypatch.setattr(data_recovery.os, "replace", actual_replace)
    monkeypatch.setattr(
        data_recovery, "_choose_backup", lambda *args: pytest.fail("Prepared recovery should resume")
    )
    store = open_store(path)
    try:
        assert store.messages(conversation)[0]["content"] == "Preserve this question"
    finally:
        store.close()
    folders = [folder for folder in (path.parent / "recovery").iterdir() if folder.is_dir()]
    assert len(folders) == 1
    for name, content in originals.items():
        assert (folders[0] / ("failed-" + name)).read_bytes() == content


def test_bad_backup_is_refused_before_any_profile_file_moves(tmp_path):
    path, originals = broken_profile(tmp_path)
    backup = tmp_path / "bad.sqlite3"
    backup.write_bytes(b"not a valid backup")
    with pytest.raises(ValueError, match="backup"):
        recover_from_backup(path, backup)
    assert not data_recovery._journal(path).exists()
    for name, content in originals.items():
        assert (path.parent / name).read_bytes() == content


def test_cancel_retains_corrupt_profile_without_empty_replacement(tmp_path, monkeypatch):
    path = tmp_path / "foundry.sqlite3"
    content = b"not a database"
    path.write_bytes(content)
    monkeypatch.setattr(data_recovery, "_choose_backup", lambda *args: None)
    with pytest.raises(RecoveryCancelled):
        open_store(path)
    assert path.read_bytes() == content


def test_chosen_backup_recovers_corrupt_startup(tmp_path, monkeypatch):
    backup, conversation = backup_file(tmp_path)
    path = tmp_path / "foundry.sqlite3"
    path.write_bytes(b"not a database")
    monkeypatch.setattr(data_recovery, "_choose_backup", lambda *args: backup)
    store = open_store(path)
    try:
        assert store.messages(conversation)[0]["content"] == "Preserve this question"
    finally:
        store.close()


def test_missing_main_file_with_wal_does_not_create_empty_profile_on_cancel(tmp_path, monkeypatch):
    path = tmp_path / "foundry.sqlite3"
    sidecar = path.with_name(path.name + "-wal")
    sidecar.write_bytes(b"recovery material")
    monkeypatch.setattr(data_recovery, "_choose_backup", lambda *args: None)
    with pytest.raises(RecoveryCancelled):
        open_store(path)
    assert not path.exists()
    assert sidecar.read_bytes() == b"recovery material"


def test_busy_database_error_does_not_offer_destructive_recovery(tmp_path, monkeypatch):
    def locked(path):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(data_recovery, "Store", locked)
    monkeypatch.setattr(data_recovery, "_choose_backup", lambda *args: pytest.fail("Busy is not corrupt"))
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        open_store(tmp_path / "foundry.sqlite3")


def test_tampered_recovery_journal_cannot_redirect_file_moves(tmp_path):
    path = tmp_path / "foundry.sqlite3"
    path.write_bytes(b"preserved")
    data_recovery._journal(path).write_text(
        json.dumps(
            {
                "version": 1,
                "database": path.name,
                "folder": "../outside",
                "sha256": "0" * 64,
                "originals": dict.fromkeys(data_recovery._names(path)),
            }
        )
    )
    with pytest.raises(RecoveryError):
        open_store(path)
    assert path.read_bytes() == b"preserved"


def test_real_process_death_during_swap_is_resumed(tmp_path):
    backup, conversation = backup_file(tmp_path)
    path, originals = broken_profile(tmp_path)
    script = """
import os
from pathlib import Path
import sys
from local_foundry import data_recovery
replace = os.replace
def interrupted(source, target):
    replace(source, target)
    if Path(target).name == 'failed-foundry.sqlite3':
        os._exit(77)
data_recovery.os.replace = interrupted
data_recovery.recover_from_backup(Path(sys.argv[1]), Path(sys.argv[2]))
"""
    # Fixed interpreter/build executable; arguments are fixtures or validated worker names.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, str(path), str(backup)],
        check=False,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 77
    assert not path.exists()
    store = open_store(path)
    try:
        assert store.messages(conversation)[0]["content"] == "Preserve this question"
    finally:
        store.close()
    folder = next(folder for folder in (path.parent / "recovery").iterdir() if folder.is_dir())
    for name, content in originals.items():
        assert (folder / ("failed-" + name)).read_bytes() == content


def test_native_cancel_dialog_retains_failed_profile(tmp_path, qtbot):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    path = tmp_path / "foundry.sqlite3"
    path.write_bytes(b"not a database")
    seen = []

    def cancel():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMessageBox) and widget.windowTitle() == "Recover saved chats":
                seen.append(True)
                widget.button(QMessageBox.StandardButton.Cancel).click()

    QTimer.singleShot(0, cancel)
    with pytest.raises(RecoveryCancelled):
        open_store(path)
    assert seen
    assert path.read_bytes() == b"not a database"


def test_native_choose_backup_dialog_recovers_profile(tmp_path, qtbot, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    backup, conversation = backup_file(tmp_path)
    path = tmp_path / "foundry.sqlite3"
    path.write_bytes(b"not a database")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(backup), "SQLite backups"))

    def choose():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMessageBox) and widget.windowTitle() == "Recover saved chats":
                for button in widget.buttons():
                    if button.text().startswith("Choose backup"):
                        button.click()

    QTimer.singleShot(0, choose)
    store = open_store(path)
    try:
        assert store.messages(conversation)[0]["content"] == "Preserve this question"
    finally:
        store.close()
