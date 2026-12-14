"""Migration checks use temporary profiles and never the user's AppData."""

import json
import sqlite3

import pytest

from local_foundry.app_paths import data_home, migrate_legacy
from local_foundry.storage import Store


def test_explicit_data_directory_is_resolved(monkeypatch, tmp_path):
    target = tmp_path / "chosen-data"
    monkeypatch.setenv("NAADAN_DATA_DIR", str(target))
    assert data_home() == target.resolve()
    assert not target.exists()


def test_migration_copies_live_wal_database_and_protected_identity_without_touching_source(tmp_path):
    source, destination = tmp_path / "original # source", tmp_path / "new-profile"
    store = Store(source / "foundry.sqlite3")
    conversation = store.conversation("Migration fixture")
    store.message(conversation, "user", "A committed message still in WAL")
    identity = source / "mobile"
    identity.mkdir()
    (identity / "identity.dpapi").write_bytes(b"opaque-protected-record-fixture")
    try:
        before = store.messages(conversation)
        assert migrate_legacy(source, destination)
        assert store.messages(conversation) == before
        assert (identity / "identity.dpapi").read_bytes() == b"opaque-protected-record-fixture"
        copied = Store(destination / "foundry.sqlite3")
        try:
            assert copied.messages(conversation) == before
            assert copied.db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            copied.close()
        assert (destination / "mobile/identity.dpapi").read_bytes() == b"opaque-protected-record-fixture"
        assert json.loads((destination / "migration.json").read_text())["original_retained"]
    finally:
        store.close()


def test_existing_destination_is_never_overwritten_by_legacy_data(tmp_path):
    source, destination = tmp_path / "legacy", tmp_path / "active"
    old = Store(source / "foundry.sqlite3")
    current = Store(destination / "foundry.sqlite3")
    try:
        old.conversation("Legacy history")
        current.conversation("Newer active history")
        assert not migrate_legacy(source, destination)
        assert current.rows("SELECT title FROM conversations") == [{"title": "Newer active history"}]
        assert old.rows("SELECT title FROM conversations") == [{"title": "Legacy history"}]
    finally:
        old.close()
        current.close()


def test_corrupt_legacy_database_is_preserved_and_never_installed(tmp_path):
    source, destination = tmp_path / "legacy", tmp_path / "active"
    source.mkdir()
    original = source / "foundry.sqlite3"
    original.write_bytes(b"not a SQLite database")
    with pytest.raises((sqlite3.DatabaseError, RuntimeError)):
        migrate_legacy(source, destination)
    assert original.read_bytes() == b"not a SQLite database"
    assert not (destination / "foundry.sqlite3").exists()
