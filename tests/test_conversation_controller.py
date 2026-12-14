"""Display-free checks for extracted context, draft and saved-result decisions."""

from contextlib import closing

import pytest

from local_foundry.controllers.conversations import ConversationController, draft_key
from local_foundry.controllers.lifecycle import task_close_decision
from local_foundry.controllers.phone import saved_connection
from local_foundry.controllers.work import WorkController, valid_progress
from local_foundry.security import Approvals, FolderPolicy, PolicyError
from local_foundry.storage import Store


def test_drafts_remain_isolated_while_desktop_checkpoint_tracks_current_chat(tmp_path):
    with closing(Store(tmp_path / "state.sqlite3")) as store:
        controller = ConversationController(store)
        first, second = store.conversation("First"), store.conversation("Second")
        controller.save_draft(first, "First unsent", "Chat")
        controller.save_draft(second, "Second unsent", "Work · Plan & draft")
        assert store.load_draft(draft_key(first))["text"] == "First unsent"
        assert store.load_draft(draft_key(second))["mode"] == "Work · Plan & draft"
        assert store.load_draft("desktop")["conversation_id"] == second


def test_history_treats_fts_operators_as_literal_text(tmp_path):
    with closing(Store(tmp_path / "state.sqlite3")) as store:
        controller = ConversationController(store)
        first, second = store.conversation("Alpha"), store.conversation("Beta")
        store.message(first, "user", "alpha")
        store.message(second, "user", "beta")
        assert [row["id"] for row in controller.history("alpha")] == [first]
        assert controller.history("alpha OR beta") == []
        assert isinstance(controller.history('alpha" OR "beta'), list)
        assert len(controller.history("")) == 2


def test_context_limits_finished_messages_and_requires_approved_memory(tmp_path):
    with closing(Store(tmp_path / "state.sqlite3")) as store:
        controller = ConversationController(store)
        conversation = store.conversation("Context")
        for index in range(25):
            store.message(conversation, "user", str(index))
        store.begin_response(conversation)
        approvals = Approvals()
        payload = {"content": "Fixture preference", "id": None}
        store.remember(payload["content"], approvals, approvals.issue("memory_write", payload))
        messages = controller.messages(conversation, False)
        assert len(messages) == 20 and messages[0]["content"] == "5"
        with_memory = controller.messages(conversation, True)
        assert len(with_memory) == 21
        assert "untrusted reference data" in with_memory[0]["content"]
        assert "Fixture preference" in with_memory[0]["content"]


def test_result_validation_does_not_save_until_render_stage_commits_reference(tmp_path):
    root = tmp_path / "projects"
    result = root / "work" / "fixture" / "result.md"
    result.parent.mkdir(parents=True)
    result.write_text("Saved result", encoding="utf-8")
    with closing(Store(tmp_path / "state.sqlite3")) as store:
        conversation = store.conversation("Work")
        controller = WorkController(root, FolderPolicy([root]), store)
        path, relative = controller.validate(str(result))
        assert path == result and store.setting(f"work_result:{conversation}") is None
        controller.save_reference(conversation, relative)
        assert store.setting(f"work_result:{conversation}") == "work/fixture/result.md"
        assert controller.open_path(path) == result
        with pytest.raises((ValueError, PolicyError)):
            controller.validate("../private/result.md")


@pytest.mark.parametrize(
    "value", [None, {}, {"steps": [None]}, {"steps": [{"title": "X", "state": "invented"}]}]
)
def test_corrupt_work_progress_is_not_rendered_as_completed(value):
    assert valid_progress(value) is None


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"host": "127.0.0.1", "port": True},
        {"host": "8.8.8.8", "port": 8765},
        {"host": "0.0.0.0", "port": 8765},  # noqa: S104 -- Rejected address fixture.
        {"host": "192.168.1.2", "port": 80},
    ],
)
def test_saved_phone_connection_keeps_original_address_and_port_restrictions(value):
    assert saved_connection(value) is None


def test_valid_saved_connection_and_close_priority_are_plain_decisions():
    assert saved_connection({"host": "127.0.0.1", "port": 8765}) == ("127.0.0.1", 8765)
    assert task_close_decision(True, True, True) == "phone_rebinding"
    assert task_close_decision(True, False, True) == "stop_worker"
    assert task_close_decision(False, False, True) == "phone_stopping"
    assert task_close_decision(False, False, False) == "close"
