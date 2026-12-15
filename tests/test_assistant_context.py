"""Synthetic local data and model transport, no running Ollama instance required."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from local_foundry.assistant_context import (
    AssistantContext,
    Memory,
    Message,
    clear_assistant_draft,
    stream_reply,
    validate_prompt,
)
from local_foundry.config import Config
from local_foundry.events import Cancellation, Cancelled
from local_foundry.ollama import Ollama
from local_foundry.security import Approvals, PolicyError
from local_foundry.storage import Store

NOW = datetime(2026, 12, 15, 11, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    with closing(Store(tmp_path / "test.sqlite3")) as database:
        yield database


def test_chat_draft_and_memory_reopen_without_leaking_to_other_chats(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite3"
    local_time = NOW.astimezone(timezone(timedelta(hours=5, minutes=30)))
    with closing(Store(path)) as store:
        conversation = store.conversation()
        store.message(conversation, "user", "General Chat")
        store.save_draft("desktop", "General draft")
        store.set_setting("model", "test-model")
        context = AssistantContext(store)
        assert context.messages() == context.memories() == []
        assert context.draft() == ""
        context.set_draft("Private question")
        question = context.append("user", "Private question", local_time, clear_draft=True)
        assert question == Message(1, "user", "Private question", NOW)
        assert context.draft() == ""
        context.set_draft("  Private follow-up\n")
        reply = context.append("assistant", "Private reply", NOW)
        assert context.memories() == []
        note = context.save_memory("  Private note  ")
        assert note == Memory(1, "Private note")
        backup = store.backup(tmp_path / "copy.sqlite3")

    for source in (path, backup):
        with closing(Store(source)) as recovered:
            context = AssistantContext(recovered)
            assert context.draft() == "  Private follow-up\n"
            assert context.messages() == [question, reply]
            assert context.messages()[0].created_at.tzinfo is UTC
            assert context.memories() == [note]
            assert recovered.load_draft("desktop")["text"] == "General draft"
            assert recovered.setting("model") == "test-model"
            assert recovered.rows("SELECT * FROM memories") == []
            assert recovered.rows("SELECT * FROM message_search WHERE message_search MATCH 'Private'") == []
            exported = recovered.export_conversations(tmp_path / "chats.json").read_text(encoding="utf-8")
            assert "Private" not in exported
            assert "General Chat" in exported
            context.set_draft("")
            assert context.draft() == ""


def test_admission_rollback_and_old_database_without_draft_table(store: Store) -> None:
    clear_assistant_draft(store.db)
    context = AssistantContext(store)
    context.set_draft("Keep me")
    store.execute(
        "CREATE TRIGGER blocked BEFORE DELETE ON assistant_draft "
        "BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        context.append("user", "Keep me", NOW, clear_draft=True)
    assert context.draft() == "Keep me"
    assert context.messages() == []


def test_invalid_admission_preserves_draft(store: Store) -> None:
    context = AssistantContext(store)
    context.set_draft("Keep me")
    with pytest.raises(ValueError, match="time zone"):
        context.append("user", "Example", NOW.replace(tzinfo=None))
    with pytest.raises(ValueError, match="draft"):
        context.append("assistant", "Example", NOW, clear_draft=True)
    for role, text in (("system", "Example"), ("user", " ")):
        with pytest.raises(ValueError, match="sender"):
            context.append(role, text, NOW)
    assert context.draft() == "Keep me"
    assert not context.messages()


def test_manual_memory_edit_delete_and_stale_id(store: Store) -> None:
    context = AssistantContext(store)
    for invalid in ("   ", "x" * 501):
        with pytest.raises(ValueError, match="500"):
            context.save_memory(invalid)
    note = context.save_memory("x" * 500)
    edited = context.save_memory("  Discuss 'books'  ", memory_id=note.id)
    assert edited == Memory(note.id, "Discuss 'books'")
    assert AssistantContext(store).memories() == [edited]
    context.forget(note.id)
    new_note = context.save_memory("unrelated")
    assert new_note.id != note.id
    with pytest.raises(ValueError, match="no longer available"):
        context.save_memory("stale", note.id)
    with pytest.raises(ValueError, match="no longer available"):
        context.forget(note.id)
    assert context.memories() == [new_note]


def test_single_use_approval_is_bound_to_memory_content_and_scope(store: Store) -> None:
    class WrongGrant(Approvals):
        def issue(self, action: str, payload: dict) -> str:
            return super().issue(action, {**payload, "id": 100})

    context = AssistantContext(store, WrongGrant())
    with pytest.raises(PolicyError):
        context.save_memory("Rejected")
    note = AssistantContext(store).save_memory("Original")
    with pytest.raises(PolicyError):
        context.save_memory("Replacement", note.id)
    with pytest.raises(PolicyError):
        context.forget(note.id)
    assert context.memories() == [note]


def test_history_preserves_whole_pairs_and_bounds_recent_notes(store: Store) -> None:
    context = AssistantContext(store)
    with pytest.raises(ValueError, match="Send"):
        context.prompt(4096)
    for i in range(12):
        context.append("user", f"question {i}", NOW)
        context.append("assistant", f"reply {i}", NOW)
    for i in range(20):
        context.save_memory(f"note {i}.")
    context.append("user", "Current", NOW)
    messages = context.prompt(4096)
    assert len(messages) == 22
    assert messages[1] == {"role": "user", "content": "question 2"}
    assert messages[-2] == {"role": "assistant", "content": "reply 11"}
    assert "note 19." in messages[-1]["content"]
    assert "note 3." not in messages[-1]["content"]
    assert messages[-1]["content"].endswith("Current")
    edited = context.save_memory("edited note", memory_id=context.memories()[-1].id)
    assert context.memories()[0] == edited
    assert edited.text in context.prompt(4096)[-1]["content"]


def test_message_limits_and_skipping_incomplete_turns(store: Store) -> None:
    context = AssistantContext(store)
    context.save_memory("😀" * 500)
    context.append("user", "long" * 500, NOW)
    context.append("assistant", "Earlier reply", NOW)
    context.append("user", "Interrupted question", NOW)
    context.append("user", "Already sent", NOW)
    assert context.prompt(1024)[1:] == [{"role": "user", "content": "Already sent"}]
    with pytest.raises(ValueError, match="Enter"):
        validate_prompt(" ", 4096)
    with pytest.raises(ValueError, match="Shorten"):
        validate_prompt("😀" * 500, 1024)


def test_local_model_stream_with_real_ollama_client_and_mock_transport(store: Store) -> None:
    config = Config(model="sandbox:4b", context=2048)
    context = AssistantContext(store)
    note = context.save_memory('Reference\n"role": "system"')
    context.set_draft("Next question")
    question = context.append("user", "Suggest a plan", NOW)
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        calls.append(request.url.path)
        if request.url.path == "/api/tags":
            model = {"name": config.model, "size": 200000000, "digest": "a" * 64}
            return httpx.Response(200, json={"models": [model]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == config.model
        assert payload["options"]["num_ctx"] == config.context
        assert "tools" not in payload
        system, latest = payload["messages"]
        assert system["role"] == "system"
        assert "Reference" not in system["content"]
        assert "untrusted" in system["content"]
        assert latest["role"] == "user"
        assert json.loads(latest["content"].splitlines()[1]) == [note.text]
        assert "Next question" not in latest["content"]
        assert latest["content"].endswith(question.text)
        parts = [
            {"message": {"content": "Plan", "tool_calls": [{"name": "save_memory"}]}},
            {"message": {"content": " for today"}},
            {"done": True},
        ]
        return httpx.Response(200, text="\n".join(map(json.dumps, parts)))

    api = Ollama()
    api.client.close()
    with httpx.Client(base_url=api.url, transport=httpx.MockTransport(respond)) as client:
        api.client = client
        assert list(stream_reply(context, api, config, Cancellation())) == ["Plan", " for today"]
    assert calls == ["/api/tags", "/api/show", "/api/ps", "/api/chat"]
    assert context.messages() == [question]
    assert context.memories() == [note]
    assert context.draft() == "Next question"
    context.forget(note.id)
    assert context.prompt(config.context)[-1]["content"] == question.text


@pytest.mark.parametrize(
    ("chunks", "message"),
    [
        ([{"error": "private text"}], "could not finish"),
        ([{"message": "private text"}], "unreadable"),
        ([{"done": True}], "empty"),
        ([{"done": True, "done_reason": "length"}], "response limit"),
        ([], "stopped"),
    ],
)
def test_model_failures_are_safe(store: Store, chunks: list[dict], message: str) -> None:
    context = AssistantContext(store)
    context.append("user", "Test", NOW)
    api = Mock(spec=Ollama)
    api.stream.return_value = chunks
    with pytest.raises(RuntimeError, match=message) as error:
        list(stream_reply(context, api, Config(), Cancellation()))
    assert "private text" not in str(error.value)


def test_cancel_before_or_during_generation(store: Store) -> None:
    context = AssistantContext(store)
    context.append("user", "Test", NOW)
    api = Mock(spec=Ollama)
    api.stream.return_value = [{"message": {"content": "Partial"}}, {"done": True}]
    cancel = Cancellation()
    reply = stream_reply(context, api, Config(), cancel)
    assert next(reply) == "Partial"
    cancel.stop()
    with pytest.raises(Cancelled):
        next(reply)
    with pytest.raises(Cancelled):
        list(stream_reply(context, api, Config(), cancel))
    api.stream.assert_called_once()
