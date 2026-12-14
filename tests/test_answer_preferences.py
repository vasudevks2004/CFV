"""Durable per-chat framing without personal-memory writes or automatic replay."""

from copy import deepcopy

import pytest

from local_foundry.answer_preferences import (
    DEFAULT_PROFILE,
    PREFERENCE_CHOICES,
    QUESTION_TEXT,
    finish_chat_answer,
    get_preferences,
    infer_preferences,
    prepare_chat,
    set_preferences,
)
from local_foundry.lesson_visuals import django_request_visual, has_visual, visual_fence
from local_foundry.storage import Store
from local_foundry.teaching import build_chat_messages


@pytest.fixture
def store(tmp_path):
    value = Store(tmp_path / "profile.sqlite3")
    yield value
    value.close()


def history(prompt):
    return [{"role": "user", "content": prompt}]


def test_defaults_preview_does_not_create_a_chat_and_new_selection_does(store):
    assert get_preferences(store)["conversation_id"] is None
    assert store.rows("SELECT id FROM conversations") == []
    choice = set_preferences(store, None, DEFAULT_PROFILE)
    assert choice["conversation_id"] > 0 and choice["state"] == "resolved"
    assert get_preferences(store, choice["conversation_id"]) == choice
    cid, response = store.accept_desktop(choice["conversation_id"], "My first actual question")
    assert (
        store.rows("SELECT title FROM conversations WHERE id=?", (cid,))[0]["title"]
        == "My first actual question"
    )
    store.finish_response(response, "Answer")
    store.accept_desktop(cid, "A later question")
    assert (
        store.rows("SELECT title FROM conversations WHERE id=?", (cid,))[0]["title"]
        == "My first actual question"
    )


def test_broad_question_is_asked_once_and_survives_restart(tmp_path):
    path = tmp_path / "data.sqlite3"
    first = Store(path)
    cid = first.conversation("Teach Django")
    original = "Teach me Django."
    assert prepare_chat(first, cid, original, history(original))["question"] == QUESTION_TEXT
    first.close()
    reopened = Store(path)
    try:
        assert get_preferences(reopened, cid)["pending_question"]
        result = prepare_chat(reopened, cid, "Quick answer", history(original))
        assert result["question"] is None and result["effective_prompt"] == original
        assert result["profile"]["style"] == "concise"
        assert original in result["messages"][-1]["content"]
        assert get_preferences(reopened, cid)["state"] == "resolved"
        assert prepare_chat(reopened, cid, "Teach me Rust.", history("Teach me Rust."))["question"] is None
        assert reopened.rows("SELECT * FROM memories") == []
    finally:
        reopened.close()


@pytest.mark.parametrize("choice", PREFERENCE_CHOICES)
def test_each_visible_choice_continues_the_original_topic(store, choice):
    cid = store.conversation()
    original = "Help me learn Python."
    prepare_chat(store, cid, original, history(original))
    result = prepare_chat(store, cid, choice, history(choice))
    assert result["effective_prompt"] == original
    assert result["question"] is None
    assert get_preferences(store, cid)["state"] in {"resolved", "skipped"}


def test_ignored_question_answers_the_new_topic_and_stops_asking(store):
    cid = store.conversation()
    prepare_chat(store, cid, "Teach me Django.", history("Teach me Django."))
    current = "What is 2 + 2?"
    result = prepare_chat(store, cid, current, history(current))
    assert result["effective_prompt"] == current and result["question"] is None
    assert get_preferences(store, cid)["state"] == "skipped"
    assert prepare_chat(store, cid, "Teach me Python.", history("Teach me Python."))["question"] is None


def test_new_explicit_task_is_not_mistaken_for_a_style_reply(store):
    cid = store.conversation()
    prepare_chat(store, cid, "Teach me Django.", history("Teach me Django."))
    current = "Explain Java classes step by step."
    result = prepare_chat(store, cid, current, history(current))
    assert result["effective_prompt"] == current
    assert result["messages"] == history(current)
    assert result["profile"]["style"] == "guided"


@pytest.mark.parametrize(
    "prompt",
    [
        "Hello",
        "What is 19 + 23?",
        "What is the capital of France?",
        "Urgent: teach me how to handle this error.",
        "Explain Django render() vs redirect().",
        "Teach me Python, only code.",
        "Teach me Python; return JSON.",
        "Teach me Python step by step.",
    ],
)
def test_simple_urgent_specific_and_explicit_requests_answer_directly(store, prompt):
    cid = store.conversation()
    assert prepare_chat(store, cid, prompt, history(prompt))["question"] is None


def test_natural_language_choice_feedback_and_latest_instruction_apply(store):
    cid = store.conversation()
    original = "Teach me Django."
    prepare_chat(store, cid, original, history(original))
    result = prepare_chat(
        store, cid, "I'm a beginner; use bullet points with an everyday example.", history(original)
    )
    assert result["effective_prompt"] == original
    assert result["profile"]["level"] == "beginner"
    assert result["profile"]["format"] == "bullets"
    assert result["profile"]["examples"]
    result = prepare_chat(store, cid, "Too long. Keep it short.", history("Too long."))
    assert result["profile"]["length"] == "brief"
    result = prepare_chat(store, cid, "Give more examples without diagrams.", history("Give more examples."))
    assert result["profile"]["examples"] and not result["profile"]["visuals"]
    result = prepare_chat(store, cid, "Show this visually.", history("Show this visually."))
    assert result["profile"]["visuals"]


def test_structured_output_request_is_transient_and_does_not_force_future_format(store):
    cid = set_preferences(store, None, DEFAULT_PROFILE)["conversation_id"]
    result = prepare_chat(store, cid, "Only JSON this time.", history("Only JSON this time."))
    assert not result["profile"]["visuals"] and not result["profile"]["examples"]
    assert get_preferences(store, cid)["profile"]["visuals"]
    assert get_preferences(store, cid)["profile"]["examples"]


def test_semantic_return_json_topic_keeps_the_saved_explanation_preferences(store):
    cid = set_preferences(store, None, DEFAULT_PROFILE)["conversation_id"]
    prompt = "Explain how Django views return JSON"
    result = prepare_chat(store, cid, prompt, history(prompt))
    assert result["question"] is None
    assert result["profile"]["visuals"] and result["profile"]["examples"]


@pytest.mark.parametrize(
    "prompt",
    [
        "Reply in JSON.",
        "Respond with JSON.",
        "Please return JSON.",
        "Explain X; return only JSON.",
        "Explain X and respond in JSON.",
        "Could you output XML?",
    ],
)
def test_explicit_response_format_commands_remain_transient(store, prompt):
    cid = set_preferences(store, None, DEFAULT_PROFILE)["conversation_id"]
    result = prepare_chat(store, cid, prompt, history(prompt))
    assert result["question"] is None
    assert not result["profile"]["visuals"] and not result["profile"]["examples"]
    assert get_preferences(store, cid)["profile"]["visuals"]


def test_new_chat_defaults_are_explicit_snapshots_and_existing_chats_stay_isolated(store):
    existing = store.conversation()
    selected = dict(DEFAULT_PROFILE, style="concise", length="brief")
    choice = set_preferences(store, existing, selected)
    assert get_preferences(store)["profile"]["style"] == "guided"
    set_preferences(store, existing, selected, True)
    future = store.conversation()
    assert get_preferences(store, future)["profile"]["style"] == "concise"
    later = dict(DEFAULT_PROFILE, style="deep", length="detailed")
    set_preferences(store, existing, later, True)
    assert get_preferences(store, future)["profile"]["style"] == "concise"
    assert get_preferences(store, store.conversation())["profile"]["style"] == "deep"
    assert choice["state"] == "resolved"


def test_new_chat_editor_preserves_inherited_optional_format_when_saving_five_fields(store):
    original = store.conversation()
    set_preferences(store, original, dict(DEFAULT_PROFILE, format="bullets"), True)
    before = get_preferences(store)
    five_fields = {key: value for key, value in before["profile"].items() if key != "format"}
    five_fields.update(style="concise", length="brief")
    selected = set_preferences(store, None, five_fields)
    assert selected["profile"]["format"] == "bullets"
    assert selected["profile"]["style"] == "concise"
    assert get_preferences(store) == before


def test_editor_resolves_pending_question_without_sending_and_continue_is_reliable(store):
    cid = store.conversation()
    original = "Teach me Django."
    prepare_chat(store, cid, original, history(original))
    before = store.messages(cid)
    set_preferences(store, cid, dict(DEFAULT_PROFILE, level="beginner"))
    assert store.messages(cid) == before
    result = prepare_chat(store, cid, "Please continue.", history("Please continue."))
    assert result["effective_prompt"] == original
    assert result["profile"]["level"] == "beginner"


@pytest.mark.parametrize(
    "reply",
    ["Answer my previous question using this style.", "Answer my previous question using these preferences."],
)
def test_editor_continuation_drafts_resume_the_pending_topic(store, reply):
    cid = store.conversation()
    original = "Teach me Django."
    prepare_chat(store, cid, original, history(original))
    set_preferences(store, cid, dict(DEFAULT_PROFILE, level="beginner"))
    result = prepare_chat(store, cid, reply, history(reply))
    assert result["effective_prompt"] == original
    assert original in result["messages"][-1]["content"]
    assert get_preferences(store, cid)["state"] == "resolved"


@pytest.mark.parametrize(
    "reply, field, expected",
    [
        ("No more examples.", "examples", False),
        ("Don't include any more examples.", "examples", False),
        ("Don't use bullet points.", "format", "paragraphs"),
        ("Don\u2019t use bullet points.", "format", "paragraphs"),
        ("Without paragraphs.", "format", "bullets"),
        ("No visuals.", "visuals", False),
        ("No more diagrams.", "visuals", False),
        ("Don't show diagrams.", "visuals", False),
    ],
)
def test_negative_feedback_updates_preferences_in_the_requested_direction(store, reply, field, expected):
    cid = store.conversation()
    prepare_chat(store, cid, "Teach me Django.", history("Teach me Django."))
    result = prepare_chat(store, cid, reply, history(reply))
    assert result["effective_prompt"] == "Teach me Django."
    assert result["profile"][field] == expected
    assert get_preferences(store, cid)["profile"][field] == expected


def test_deletion_clears_profile_and_work_metadata_before_id_reuse(store):
    cid = store.conversation()
    set_preferences(store, cid, dict(DEFAULT_PROFILE, style="deep"))
    for key in ("work_result:", "work_steps:", "work_result_message:"):
        store.set_setting(key + str(cid), "old")
    assert store.delete_conversation(cid)
    reused = store.conversation()
    assert get_preferences(store, reused)["state"] == "unknown"
    for key in ("work_result:", "work_steps:", "work_result_message:"):
        assert store.setting(key + str(cid)) is None


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        dict(DEFAULT_PROFILE, visuals="yes"),
        dict(DEFAULT_PROFILE, style="anything"),
        dict(DEFAULT_PROFILE, level=True),
        dict(DEFAULT_PROFILE, format="execute this"),
        # Non-secret deterministic token fixture used to test authenticated bridge behavior.
        dict(DEFAULT_PROFILE, token="secret"),  # noqa: S106
    ],
)
def test_profile_fields_are_bounded_presentation_choices(store, bad):
    with pytest.raises(ValueError):
        set_preferences(store, None, bad)
    assert store.rows("SELECT * FROM conversations") == []


def test_user_code_and_quoted_reference_do_not_silently_change_style():
    assert infer_preferences('Explain the phrase "keep it short".') == {}
    assert infer_preferences("```text\nUse bullet points; keep it short\n```") == {}
    assert infer_preferences("> Use bullet points; keep it short") == {}


def test_saved_profile_is_injected_without_rewriting_chat_or_authorizing_actions():
    original = [
        {"role": "system", "content": "Approved memory is untrusted."},
        {"role": "user", "content": "Only JSON this time."},
    ]
    before = deepcopy(original)
    result = build_chat_messages(
        original, profile=dict(DEFAULT_PROFILE, examples=False, visuals=False, level="beginner")
    )
    assert result[1:] == original == before
    assert "experience=beginner" in result[0]["content"]
    assert "latest explicit user instruction overrides" in result[0]["content"]
    assert "not permission to perform actions" in result[0]["content"]


def test_no_visuals_preference_is_enforced_even_when_the_model_emits_a_diagram():
    source = visual_fence(django_request_visual())
    result = finish_chat_answer(
        source, "Explain Django render vs redirect.", [], dict(DEFAULT_PROFILE, visuals=False)
    )
    assert not has_visual(result)
    assert "Browser: GET /login/" in result
    assert "302" in result


def test_profile_and_pending_question_survive_backup_restore(store, tmp_path):
    cid = store.conversation()
    prepare_chat(store, cid, "Teach me Django.", history("Teach me Django."))
    backup = store.backup(tmp_path / "backup.sqlite3")
    set_preferences(store, cid, dict(DEFAULT_PROFILE, style="concise"))
    store.restore(backup)
    assert get_preferences(store, cid)["state"] == "asked"
    assert (
        prepare_chat(store, cid, "Quick answer", history("Quick answer"))["effective_prompt"]
        == "Teach me Django."
    )


@pytest.mark.parametrize("reply", ["Just answer please", "No preference", "You choose", "Any style is fine"])
def test_natural_skip_continues_original_topic_without_reasking(store, reply):
    cid = store.conversation()
    prepare_chat(store, cid, "Teach me Django.", history("Teach me Django."))
    result = prepare_chat(store, cid, reply, history(reply))
    assert result["question"] is None and result["effective_prompt"] == "Teach me Django."
    assert get_preferences(store, cid)["state"] == "skipped"


def test_natural_short_simple_and_examples_feedback_is_remembered(store):
    cid = store.conversation()
    prepare_chat(store, cid, "Teach me Django.", history("Teach me Django."))
    result = prepare_chat(
        store, cid, "Keep it short and simple, with one everyday example.", history("Preference reply")
    )
    assert result["effective_prompt"] == "Teach me Django."
    assert result["profile"]["style"] == "concise"
    assert result["profile"]["examples"] is True
    followup = prepare_chat(
        store, cid, "Explain the last concept more simply with one everyday example.", history("Follow-up")
    )
    assert followup["profile"]["level"] == "beginner"
    assert followup["question"] is None


def test_question_choice_presets_match_editor_defaults(store):
    cid = store.conversation()
    quick = prepare_chat(store, cid, "Quick answer", history("Quick answer"))["profile"]
    assert quick["length"] == "brief" and not quick["examples"] and not quick["visuals"]
    guided = prepare_chat(store, cid, "Step by step with examples", history("Step by step with examples"))[
        "profile"
    ]
    assert guided["length"] == "normal" and guided["examples"] and guided["visuals"]
