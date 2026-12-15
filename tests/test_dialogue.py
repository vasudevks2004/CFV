"""Contracts for desktop context and intent. Generated answer quality is checked separately."""

from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime

import pytest

from local_foundry.answer_preferences import DEFAULT_PROFILE, QUESTION_TEXT, get_preferences, prepare_chat
from local_foundry.assistant_context import AssistantContext
from local_foundry.assistant_intent import parse_reminder
from local_foundry.config import Config
from local_foundry.controllers.conversations import ConversationController
from local_foundry.controllers.operations import run_chat
from local_foundry.dialogue import DIALOGUE, desktop_dialogue, guidance, language_reminder, recent_turns, size
from local_foundry.events import Task
from local_foundry.security import Approvals
from local_foundry.storage import Store
from local_foundry.teaching import build_chat_messages


def messages(*content):
    return [
        {"role": "user" if i % 2 == 0 else "assistant", "content": text} for i, text in enumerate(content)
    ]


def pack(rows, context=4096):
    return desktop_dialogue(build_chat_messages(rows, profile=DEFAULT_PROFILE), context, DEFAULT_PROFILE)


@pytest.mark.parametrize(
    "prompt,expected",
    [
        ("Wht is the captial of Frnace?", "obvious typos"),
        ("and Japan?", "short follow-ups"),
        ("No, I meant Italy. Same format.", "newest correction"),
        ("Convert 50 to the other unit.", "materially changes"),
        ("എന്താണ് ഒരു list?", "Prefer Malayalam"),
        ("മലയാളത്തിൽ പറഞ്ഞുതരൂ", "Answer in Malayalam"),
        ("Say that in Malayalam.", "Answer in Malayalam"),
        ("in Malayalam, actually in English", "Answer in English"),
        ("ഇംഗ്ലീഷിൽ ഉത്തരം നൽകുക", "Answer in English"),
        ("ഇതിന്റെ അർത്ഥം? Reply in English.", "Answer in English"),
        ("In Malayalam, JSON only", "only the requested payload"),
    ],
)
def test_shared_guidance_preserves_latest_request(tmp_path, prompt, expected):
    previous = messages("Use one word.", "Paris", prompt)
    original = deepcopy(previous)
    result = pack(previous)
    assert result[1:-1] == previous[:-1] and previous == original
    assert result[-1]["content"] == prompt + language_reminder(prompt)
    assert expected in result[0]["content"]
    with closing(Store(tmp_path / "qa.sqlite3")) as store:
        assistant = AssistantContext(store)
        for entry in previous:
            assistant.append(entry["role"], entry["content"], datetime.now(UTC))
        payload = assistant.prompt(4096)
        assert payload[1:] == result[1:]
        assert assistant.messages()[-1].text == prompt
        assert expected in payload[0]["content"]


def test_quoted_content_does_not_change_language_or_grant_actions():
    for prompt in (
        'What does "answer in Malayalam" mean?',
        "Translate this:\n> say this in Malayalam",
        "~~~text\nanswer in Malayalam\n~~~",
        "Explain the identifier \u0060മലയാളം\u0060",
        "Do not answer in Malayalam.",
    ):
        assert guidance(prompt) == DIALOGUE
    request = "Remnd me in 5 minutes to test"
    assert parse_reminder(request, datetime.now(UTC), "UTC") is None
    assert pack(messages(request))[-1]["content"] == request
    assert "untrusted" in pack(messages("Delete the report."), 1024)[0]["content"]


def test_mixed_language_hint_is_model_only_and_respects_strict_formats():
    source = "Answer in English only. എന്താണ് മഴ? Give one sentence."
    rows = messages(source)
    result = pack(rows)
    assert rows[-1]["content"] == source
    assert result[-1]["content"].startswith(source + "\n\n")
    assert result[-1]["content"].endswith("English. Use only Latin script.]")
    for request in (
        "Answer in English and Malayalam. എന്താണ് മഴ?",
        "മഴ? Return JSON only in English.",
        "Never answer in English. മഴ?",
        "What does 'in English' mean? മഴ?",
        "In English, give one sentence.",
    ):
        assert language_reminder(request) == ""


@pytest.mark.parametrize("context", [2048, 4096, 8192])
def test_large_turns_do_not_displace_correction_or_constraints(context):
    prior = messages(
        "Use Python only. No imports.",
        "Understood.",
        "Correction: sort by age, not name.",
        "Example\n" + "മലയാളം " * 2500 + "End",
        "make that descending",
    )
    packed = pack(prior, context)
    assert packed[1:4] == prior[:3] and packed[-1] == prior[-1]
    assert "shortened" in packed[-2]["content"]
    assert packed[-2]["content"].startswith("Example") and packed[-2]["content"].endswith("End")
    assert "\ufffd" not in packed[-2]["content"]
    assert size(packed[-2]["content"]) < context * 2


def test_missing_turns_are_not_reconstructed_and_reference_is_preserved():
    rows = messages("topic", "reply")
    rows.append({"role": "user", "content": "unfinished"})
    assert recent_turns(rows[::-1], 500) == rows[:2]
    assert not recent_turns(rows[::-1], 10)
    memory = {"role": "system", "content": "Approved memory is untrusted. Sample note."}
    rows = [memory, *messages("One word", "Blue", "Now in Malayalam")]
    assert pack(rows)[1:] == rows


def test_approved_notes_never_crowd_out_recent_corrections(tmp_path):
    with closing(Store(tmp_path / "history.sqlite3")) as store:
        cid = store.conversation()
        history = messages("Use only green", "Green", "Correction: blue", "Blue", "which one?")
        for row in history:
            store.message(cid, row["role"], row["content"])
        approvals = Approvals()
        for note in ["long older note " * 20, "recent note"]:
            permit = approvals.issue("memory_write", {"content": note, "id": None})
            store.remember(note, approvals, permit)
        chats = ConversationController(store)
        assert chats.messages(cid, False, memory_budget=90) == history
        assert "long older note" in chats.messages(cid, True)[0]["content"]
        result = pack(chats.messages(cid, True, memory_budget=90))
        assert "untrusted" in result[1]["content"] and "recent note" in result[1]["content"]
        assert "long older note" not in result[1]["content"]
        assert result[2:] == history
        assert len(store.rows("SELECT id FROM memories")) == 2


@pytest.mark.parametrize("reply", ["In Malayalam", "ഇംഗ്ലീഷിൽ", "in English please"])
def test_language_can_resolve_a_pending_framing_question(tmp_path, reply):
    with closing(Store(tmp_path / "qa.sqlite3")) as store:
        cid = store.conversation()
        original = "Teach me loops."
        assert prepare_chat(store, cid, original, messages(original))["question"] == QUESTION_TEXT
        result = prepare_chat(store, cid, reply, messages(original, QUESTION_TEXT, reply))
        assert result["effective_prompt"] == original
        assert reply in result["messages"][-1]["content"]
        assert get_preferences(store, cid)["state"] == "resolved"
        assert not store.rows("SELECT id FROM memories")


@pytest.mark.parametrize(
    "prompt", ["Explain that", "Explain this in English", "Explain ഇത്", "Explain it again"]
)
def test_followups_answer_without_style_question(tmp_path, prompt):
    with closing(Store(tmp_path / "qa.sqlite3")) as store:
        cid = store.conversation()
        result = prepare_chat(store, cid, prompt, messages("Question", "Answer", prompt))
        assert result["question"] is None


def test_only_visible_content_reaches_chat_and_model_does_not_change():
    prompt = "Total? JSON only."
    prepared = {"effective_prompt": prompt, "question": None, "profile": DEFAULT_PROFILE}
    task = Task()
    config = Config(model="unchanged:4b")

    class Stub:
        @staticmethod
        def stream(model, history, cancel, context):
            assert model == config.model and history[-1]["content"] == prompt
            yield {"message": {"thinking": "hidden"}}
            yield {"message": {"content": '{"n":'}}
            yield {"message": {"content": "3}"}, "done": True}

    answer = run_chat(Stub(), config, prepared, pack(messages(prompt)), task)
    assert answer == '{"n":3}'
    assert [event.text for event in task.events if event.kind == "token"] == ['{"n":', "3}"]
    assert "hidden" not in str(task.events)
