"""Synthetic tests for the audited chat board's bounded local state."""

from types import SimpleNamespace
from unittest.mock import Mock

from local_foundry.storage import Store
from local_foundry.ui.exact_chat_state import CHAT_RENDER_SCRIPT, chat_snapshot


def test_exact_chat_only_current_conversation_and_live_buffer(tmp_path):
    store = Store(tmp_path / "local.db")
    current = store.conversation("Current")
    unrelated = store.conversation("Other")
    store.message(unrelated, "user", "Never export this")
    store.message(current, "user", "Visible request")
    live_id = store.message(current, "assistant", "Persisted", "working")
    title = Mock()
    title.toolTip.return_value = "Current conversation"
    window = SimpleNamespace(
        conversation_id=current,
        conversation_title=title,
        store=store,
        live_response_id=live_id,
        partial="Fresh ",
        pending_tokens="<img onerror=alert(1)>",
    )
    snapshot = chat_snapshot(window)
    assert snapshot["title"] == "Current conversation"
    assert [row["content"] for row in snapshot["messages"]] == [
        "Visible request",
        "Fresh <img onerror=alert(1)>",
    ]
    assert snapshot["messages"][1]["status"] == "working"
    assert store.messages(current)[-1]["content"] == "Persisted"
    assert "innerHTML" not in CHAT_RENDER_SCRIPT


def test_exact_chat_bounds_history_and_per_message_size(tmp_path):
    store = Store(tmp_path / "local.db")
    conversation = store.conversation("Current")
    for i in range(82):
        store.message(conversation, "user", f"message {i}")
    store.message(conversation, "assistant", "x" * 30_000)
    title = Mock()
    title.toolTip.return_value = ""
    title.text.return_value = "Current"
    window = SimpleNamespace(
        conversation_id=conversation, conversation_title=title, store=store, live_response_id=None
    )
    result = chat_snapshot(window)
    assert result["older"]
    assert len(result["messages"]) == 80
    assert result["messages"][0]["content"] == "message 3"
    assert len(result["messages"][-1]["content"]) == 24_000
    assert result["messages"][-1]["content"].endswith("…")
