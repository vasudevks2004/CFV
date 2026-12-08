import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from local_foundry.storage import SCHEMA_VERSION, Store


def legacy_database(path):
    original = Store(path)
    conversation = original.conversation("Existing v0 chat")
    original.message(conversation, "user", "A preserved question")
    original.close()
    with sqlite3.connect(path) as database:
        database.executescript(
            "DROP TABLE phone_jobs; DROP TABLE drafts; DROP TRIGGER messages_au; PRAGMA user_version=0;"
        )
    return conversation


def test_v0_database_migrates_without_losing_data_and_keeps_original_backup(tmp_path):
    path = tmp_path / "foundry.sqlite3"
    conversation = legacy_database(path)
    store = Store(path)
    try:
        assert store.schema_version == SCHEMA_VERSION
        assert store.messages(conversation)[0]["content"] == "A preserved question"
        assert store.rows("SELECT rowid FROM message_search WHERE message_search MATCH 'preserved'")
        backups = list((tmp_path / "backups").glob("before-migration-*.sqlite3"))
        assert len(backups) == 1
        assert Store.validate_backup(backups[0])["schema_version"] == 0
        assert store.load_draft("desktop") is None
    finally:
        store.close()


def test_future_database_version_is_refused_without_rewriting_it(tmp_path):
    path = tmp_path / "newer.sqlite3"
    with sqlite3.connect(path) as database:
        database.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError, match="newer"):
        Store(path)
    with sqlite3.connect(path) as database:
        assert database.execute("PRAGMA user_version").fetchone()[0] == 999


def test_partial_response_recovers_as_stopped_and_fts_tracks_checkpoint_updates(tmp_path):
    path = tmp_path / "foundry.sqlite3"
    store = Store(path)
    conversation = store.conversation("Interrupted draft")
    response = store.begin_response(conversation)
    store.checkpoint_response(response, "obsoleteword")
    store.checkpoint_response(response, "recoveredword partial response")
    assert not store.rows("SELECT rowid FROM message_search WHERE message_search MATCH 'obsoleteword'")
    store.close()
    recovered = Store(path)
    try:
        assert recovered.messages(conversation) == [
            {"role": "assistant", "content": "recoveredword partial response", "status": "stopped"}
        ]
        assert recovered.rows("SELECT rowid FROM message_search WHERE message_search MATCH 'recoveredword'")
        assert recovered.recover_interrupted() == 0
    finally:
        recovered.close()


def test_drafts_survive_restart_and_conversation_deletion_cleans_related_data(tmp_path):
    path = tmp_path / "foundry.sqlite3"
    store = Store(path)
    conversation = store.conversation("Remove everything in this chat")
    store.save_draft("desktop", "Unsent private draft", conversation, "Work")
    job, created = store.accept_phone_job(str(uuid4()), "digest", str(uuid4()), "Hello", conversation, "chat")
    assert created
    store.checkpoint_phone_job(job["id"], "Completed", [], state="finished")
    store.close()
    recovered = Store(path)
    try:
        assert recovered.load_draft("desktop")["text"] == "Unsent private draft"
        assert recovered.delete_conversation(conversation)
        assert recovered.load_draft("desktop") is None
        assert recovered.phone_job(job_id=job["id"]) is None
        with pytest.raises(ValueError, match="deleted conversation"):
            recovered.accept_phone_job(job["request_id"], job["digest"], str(uuid4()), "Hello", None, "chat")
        assert recovered.rows("SELECT * FROM conversations") == []
        assert recovered.rows("SELECT * FROM messages") == []
        recovered.save_draft("new", "Keep until cleared")
        recovered.save_draft("new", "")
        assert recovered.load_draft("new") is None
    finally:
        recovered.close()


def test_backup_and_restore_are_consistent_and_create_a_recoverable_safety_copy(tmp_path):
    store = Store(tmp_path / "live.sqlite3")
    try:
        conversation = store.conversation("Original")
        store.message(conversation, "user", "originalsearchword")
        store.save_draft("desktop", "Original draft")
        backup = store.backup(tmp_path / "original.sqlite3")
        assert Store.validate_backup(backup)["conversations"] == 1
        store.message(conversation, "assistant", "newersearchword")
        store.save_draft("desktop", "Newer draft")
        safety = store.restore(backup)
        assert safety.exists()
        assert store.messages(conversation) == [
            {"role": "user", "content": "originalsearchword", "status": "finished"}
        ]
        assert store.load_draft("desktop")["text"] == "Original draft"
        assert not store.rows("SELECT rowid FROM message_search WHERE message_search MATCH 'newersearchword'")
        with sqlite3.connect(safety) as saved:
            assert (
                saved.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()[0]
                == "newersearchword"
            )
        store.message(conversation, "assistant", "Still writable after restore")
        assert store.messages(conversation)[-1]["status"] == "finished"
    finally:
        store.close()


def test_restore_migrates_a_private_copy_of_a_legacy_backup(tmp_path):
    legacy = tmp_path / "legacy.sqlite3"
    conversation = legacy_database(legacy)
    store = Store(tmp_path / "live.sqlite3")
    try:
        store.restore(legacy)
        assert store.schema_version == SCHEMA_VERSION
        assert store.messages(conversation)[0]["content"] == "A preserved question"
        store.save_draft("desktop", "Works after migration")
        assert store.load_draft("desktop")["text"] == "Works after migration"
        with sqlite3.connect(legacy) as original:
            assert original.execute("PRAGMA user_version").fetchone()[0] == 0
    finally:
        store.close()


def test_bad_backups_and_busy_restore_never_replace_live_data(tmp_path):
    store = Store(tmp_path / "live.sqlite3")
    try:
        conversation = store.conversation("Keep me")
        backup = store.backup(tmp_path / "valid.sqlite3")
        corrupt = tmp_path / "corrupt.sqlite3"
        corrupt.write_bytes(b"not sqlite data")
        with pytest.raises(ValueError):
            store.restore(corrupt)
        assert store.rows("SELECT title FROM conversations") == [{"title": "Keep me"}]
        response = store.begin_response(conversation)
        with pytest.raises(RuntimeError, match="Finish or stop"):
            store.restore(backup)
        store.finish_response(response, "Stopped", "stopped")
        with pytest.raises(ValueError):
            store.backup(store.path)
    finally:
        store.close()


def test_exports_and_daily_backup_are_readable_without_changing_live_data(tmp_path):
    store = Store(tmp_path / "live.sqlite3")
    try:
        conversation = store.conversation("Malayalam മലയാളം")
        store.message(conversation, "user", "A saved message")
        first = store.auto_backup()
        assert store.auto_backup() == first
        exported = store.export_conversations(tmp_path / "export.json")
        assert (
            json.loads(exported.read_text(encoding="utf-8"))["conversations"][0]["messages"][0]["content"]
            == "A saved message"
        )
        markdown = store.export_conversations(tmp_path / "export.md", "markdown")
        assert "Malayalam മലയാളം" in markdown.read_text(encoding="utf-8")
        with pytest.raises(ValueError):
            store.export_conversations(Path(store.path))
        assert Store.validate_backup(store.path)["conversations"] == 1
    finally:
        store.close()
