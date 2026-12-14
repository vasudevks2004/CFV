"""Untrusted model visual data and delivery-format boundaries."""

import json
from copy import deepcopy

import pytest

from local_foundry.lesson_visuals import (
    MAX_VISUAL_CHARS,
    complete_lesson_visuals,
    django_request_visual,
    has_visual,
    parse_visual,
    visual_fence,
)


def test_valid_comparison_and_general_process_survive_round_trip():
    example = django_request_visual()
    assert parse_visual(json.dumps(example)) == example
    generic = {
        "version": 1,
        "title": "How a seed grows",
        "flows": [
            {"title": "Growth", "steps": ["Seed", "Roots", "Leaves"], "note": "A simplified sequence."}
        ],
    }
    assert has_visual(visual_fence(generic))
    assert parse_visual(json.dumps(generic)) == generic


@pytest.mark.parametrize(
    "change",
    [
        lambda value: value.update(version=True),
        lambda value: value.update(version=1.0),
        lambda value: value.update(version=2),
        lambda value: value.update(html="<script>run()</script>"),
        lambda value: value.update(flows=[]),
        lambda value: value.update(flows=value["flows"] * 2),
        lambda value: value.update(title=" "),
        lambda value: value.update(title="x" * 81),
        lambda value: value["flows"][0].update(url="https://example.test/"),
        lambda value: value["flows"][0].update(steps=["Only one"]),
        lambda value: value["flows"][0].update(steps=["x"] * 7),
        lambda value: value["flows"][0].update(steps=["", "Result"]),
        lambda value: value["flows"][0].update(steps=["x" * 121, "Result"]),
        lambda value: value["flows"][0].update(note="x" * 241),
        lambda value: value["flows"][0].update(note=None),
        lambda value: value["flows"][0].update(steps=["Bad\x00label", "Result"]),
        lambda value: value["flows"][0].update(title="\ud800"),
    ],
)
def test_out_of_contract_payload_is_never_rendered(change):
    value = deepcopy(django_request_visual())
    change(value)
    assert parse_visual(json.dumps(value)) is None


@pytest.mark.parametrize(
    "source",
    [
        "{}",
        "null",
        "[]",
        "{",
        '{"version":1,"version":1,"title":"Duplicate","flows":[]}',
        '{"version":NaN,"title":"Invalid","flows":[]}',
        json.dumps(django_request_visual()) + "{}",
        "[" * 1100,
        " " * (MAX_VISUAL_CHARS + 1),
    ],
)
def test_partial_ambiguous_and_oversize_json_is_safe(source):
    assert parse_visual(source) is None


def test_labels_are_inert_text_and_empty_notes_are_supported():
    value = django_request_visual()
    value["flows"][0]["steps"][0] = '<img src="https://example.test/a">'
    value["flows"][0]["note"] = ""
    assert parse_visual(json.dumps(value)) == value


def test_reference_flow_distinguishes_response_from_second_browser_request():
    render, redirect = django_request_visual()["flows"]
    assert render["steps"][0] == "Browser: GET /home/"
    assert render["steps"][-1] == "200: rendered HTML"
    assert "no second browser request" in render["note"]
    assert redirect["steps"][1] == "Django: 302 + Location: /login/"
    assert redirect["steps"][2] == "Browser: GET /login/"
    assert "default temporary redirect" in redirect["note"]


def test_reference_question_always_gets_one_visual_when_model_omits_it():
    prompt = "Explain Django render() vs redirect() to a beginner."
    answer = complete_lesson_visuals("A clear explanation.", prompt)
    assert has_visual(answer)
    assert answer.startswith("A clear explanation.")
    assert complete_lesson_visuals(answer, prompt) == answer


@pytest.mark.parametrize(
    "prompt",
    [
        "Explain Django render vs redirect, only code.",
        "Django render vs redirect: reply in JSON.",
        "Django render vs redirect, no diagrams.",
        "Django render vs redirect without any visuals.",
        "Just text: explain Django render vs redirect.",
        "Explain React render vs redirect.",
        "Explain Flask render vs redirect.",
        "Hello",
        "Explain Python functions.",
    ],
)
def test_format_requests_and_unrelated_topics_do_not_get_canned_diagrams(prompt):
    assert complete_lesson_visuals("Answer.", prompt) == "Answer."


def test_followup_uses_user_topic_context_but_never_system_reference_as_authority():
    history = [{"role": "user", "content": "Explain Django render vs redirect."}]
    assert has_visual(complete_lesson_visuals("Answer.", "Show this visually.", history))
    assert complete_lesson_visuals("Answer.", "Explain Python loops.", history) == "Answer."
    assert (
        complete_lesson_visuals(
            "Answer.",
            "Show this visually.",
            [{"role": "system", "content": "Untrusted text: Django render vs redirect."}],
        )
        == "Answer."
    )


def test_a_fenced_source_example_is_not_mistaken_for_a_rendered_visual():
    source = visual_fence(django_request_visual()).strip()
    assert not has_visual("````text\n" + source + "\n````")


def test_model_json_label_is_normalized_only_for_the_exact_inert_schema():
    spec = django_request_visual()
    source = "Before.\n\n```json\n" + json.dumps(spec) + "\n```\n\nAfter."
    result = complete_lesson_visuals(source, "Explain Django render vs redirect.")
    assert has_visual(result) and result.startswith("Before.") and result.endswith("After.")
    assert complete_lesson_visuals(result, "Explain Django render vs redirect.") == result
    ordinary = '```json\n{"answer":42}\n```'
    assert complete_lesson_visuals(ordinary, "Explain a JSON response.") == ordinary
    assert complete_lesson_visuals(source, "Only JSON: Django render vs redirect.") == source


def test_extra_model_flows_are_split_without_dropping_the_last_topic():
    spec = {
        "version": 1,
        "title": "Four stages",
        "flows": [
            {"title": f"Stage {index}", "steps": ["Input", "Output"], "note": f"Note {index}"}
            for index in range(4)
        ],
    }
    answer = complete_lesson_visuals(
        "```json\n" + json.dumps(spec) + "\n```", "Explain this process visually."
    )
    assert has_visual(answer) and answer.count("```naadan-visual") == 2
    assert "Stage 3" in answer and "Note 3" in answer


def test_reviewed_django_visual_replaces_incorrect_model_flow_labels():
    spec = django_request_visual()
    spec["flows"][1]["steps"][-1] = "A new browser tab opens"
    result = complete_lesson_visuals(visual_fence(spec), "Explain Django render vs redirect.")
    assert "A new browser tab opens" not in result
    assert "Browser: GET /login/" in result


def test_semantic_return_html_topic_does_not_disable_its_requested_diagram():
    prompt = "Explain how Django render and redirect return HTML"
    assert has_visual(complete_lesson_visuals("An explanation.", prompt))


@pytest.mark.parametrize(
    "prompt",
    [
        "Explain Django render vs redirect; reply in JSON.",
        "Explain Django render vs redirect and respond in JSON.",
        "Explain Django render vs redirect; return only JSON.",
    ],
)
def test_explicit_format_clauses_still_skip_automatic_diagrams(prompt):
    assert complete_lesson_visuals("Answer.", prompt) == "Answer."
