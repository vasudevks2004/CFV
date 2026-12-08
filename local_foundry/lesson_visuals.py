"""Small declarative teaching diagrams; never HTML, actions, files or URLs to load."""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NoReturn

from markdown_it import MarkdownIt

FIRST_PRINTABLE_CODEPOINT = 32
FIRST_SURROGATE_CODEPOINT = 55296
LAST_SURROGATE_CODEPOINT = 57343
MAX_VISUAL_FLOWS = 3
MIN_VISUAL_STEPS = 2
MAX_VISUAL_STEPS = 6
MAX_PENDING_VISUAL_FLOWS = 9

VISUAL_LANGUAGE = "naadan-visual"
MAX_VISUAL_CHARS = 32768
_MARKDOWN = MarkdownIt("commonmark")


def _object(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate visual field")
        result[key] = value
    return result


def _constant(value: str) -> NoReturn:
    raise ValueError("Non-finite visual value")


def _text(value: object, limit: int, *, empty: bool = False) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= limit
        and (empty or bool(value.strip()))
        and not any(
            (ord(char) < FIRST_PRINTABLE_CODEPOINT and char not in "\n\t")
            or FIRST_SURROGATE_CODEPOINT <= ord(char) <= LAST_SURROGATE_CODEPOINT
            for char in value
        )
    )


def parse_visual(source: str) -> dict | None:
    """Validate an inert, bounded visual block. Invalid/partial source is not rendered."""
    if not isinstance(source, str) or len(source) > MAX_VISUAL_CHARS:
        return None
    try:
        value = json.loads(source, object_pairs_hook=_object, parse_constant=_constant)
        if (
            not isinstance(value, dict)
            or set(value) != {"version", "title", "flows"}
            or type(value["version"]) is not int
            or value["version"] != 1
            or not _text(value["title"], 80)
            or not isinstance(value["flows"], list)
            or not 1 <= len(value["flows"]) <= MAX_VISUAL_FLOWS
        ):
            return None
        for flow in value["flows"]:
            if (
                not isinstance(flow, dict)
                or set(flow) != {"title", "steps", "note"}
                or not _text(flow["title"], 80)
                or not _text(flow["note"], 240, empty=True)
                or not isinstance(flow["steps"], list)
                or not MIN_VISUAL_STEPS <= len(flow["steps"]) <= MAX_VISUAL_STEPS
                or not all(_text(step, 120) for step in flow["steps"])
            ):
                return None
        return value
    except (ValueError, TypeError, RecursionError):
        return None


def visual_fence(spec: dict) -> str:
    source = json.dumps(spec, ensure_ascii=False, separators=(",", ":"))
    if parse_visual(source) is None:
        raise ValueError("Invalid teaching diagram")
    return "\n\n```" + VISUAL_LANGUAGE + "\n" + source + "\n```"


def has_visual(text: str) -> bool:
    return any(
        token.type == "fence"
        and token.info.strip() == VISUAL_LANGUAGE
        and parse_visual(token.content) is not None
        for token in _MARKDOWN.parse(text)
    )


def django_request_visual() -> dict:
    """An illustrative default GET flow, checked against Django's shortcut docs."""
    return {
        "version": 1,
        "title": "Django: render() vs redirect()",
        "flows": [
            {
                "title": "render() — return the page",
                "steps": ["Browser: GET /home/", "Django: template + context", "200: rendered HTML"],
                "note": (
                    'Example: render(request, "home.html"). The address stays /home/; '
                    "no second browser request."
                ),
            },
            {
                "title": "redirect() — go to another URL",
                "steps": [
                    "Browser: GET /home/",
                    "Django: 302 + Location: /login/",
                    "Browser: GET /login/",
                    "Target view returns its response",
                ],
                "note": (
                    'Example: redirect("/login/"). The browser makes a new request '
                    "and the address changes. 302 is the default temporary redirect."
                ),
            },
        ],
    }


def _format_excludes_visual(prompt: str) -> bool:
    return bool(
        re.search(
            r"\b(?:no|without|skip|omit|don't|do not)\s+(?:(?:any|the|a|all)\s+)?"
            r"(?:visuals?|diagrams?|flowcharts?|charts?)\b|"
            r"\b(?:only|just)\b.{0,32}\b(?:code|json|text|html|csv|xml)\b|"
            r"\b(?:code|json|text|html|csv|xml)[ -]only\b|"
            r"(?:^|[;:.!?\n,]|\band\b)\s*(?:(?:please|can you|could you|would you)\s+)?"
            r"(?:reply|respond|return|output)\b.{0,45}\b(?:json|code|html|csv|xml)\b",
            prompt,
            re.IGNORECASE,
        )
    )


def _django_requested(prompt: str, history: Sequence[Mapping[str, Any]]) -> bool:
    questions = [str(item.get("content", "")) for item in history if item.get("role") == "user"][-4:]
    context = "\n".join(questions)[-12000:]
    subject = prompt
    if re.search(r"\b(?:this|that|it|last)\b", prompt, re.IGNORECASE) and re.search(
        r"visual|diagram|flow", prompt, re.IGNORECASE
    ):
        subject += "\n" + context
    return not (
        not re.search(r"\bdjango\b", prompt + "\n" + context, re.IGNORECASE)
        or not re.search(r"\brender\b", subject, re.IGNORECASE)
        or not re.search(r"\bredirect\b", subject, re.IGNORECASE)
        or re.search(r"\b(?:flask|react|nextjs|rails|laravel)\b", prompt, re.IGNORECASE)
    )


def _model_visual_parts(source: str) -> list[dict]:
    """Normalize a model's valid data into bounded display blocks, keeping every flow."""
    if len(source) > MAX_VISUAL_CHARS:
        return []
    try:
        value = json.loads(source, object_pairs_hook=_object, parse_constant=_constant)
        if (
            not isinstance(value, dict)
            or set(value) != {"version", "title", "flows"}
            or not isinstance(value["flows"], list)
            or not 1 <= len(value["flows"]) <= MAX_PENDING_VISUAL_FLOWS
        ):
            return []
        parts = [
            dict(value, flows=value["flows"][index : index + 3]) for index in range(0, len(value["flows"]), 3)
        ]
        if not all(parse_visual(json.dumps(part)) is not None for part in parts):
            return []
        if len(parts) > 1:
            for index, part in enumerate(parts, 1):
                part["title"] = part["title"][:70] + f" ({index}/{len(parts)})"
        return parts
    except (ValueError, TypeError, RecursionError):
        return []


def _normalize_model_visuals(answer: str, *, reviewed_django: bool) -> str:
    # Small models commonly label the requested payload `json`. Recognize only
    # this exact inert schema; ordinary JSON examples remain ordinary code.
    rows = answer.splitlines(keepends=True)
    replacements = []
    remaining = 3
    for token in _MARKDOWN.parse(answer):
        if token.type != "fence" or token.level != 0 or token.info.strip() not in {"json", VISUAL_LANGUAGE}:
            continue
        parts = _model_visual_parts(token.content)
        if not parts or len(parts) > remaining or token.map is None:
            continue
        topic = " ".join(
            part["title"] + " " + " ".join(flow["title"] for flow in part["flows"]) for part in parts
        )
        if (
            reviewed_django
            and re.search(r"\brender\b", topic, re.I)
            and re.search(r"\bredirect\b", topic, re.I)
        ):
            parts = [django_request_visual()]
        if (
            token.info.strip() == VISUAL_LANGUAGE
            and len(parts) == 1
            and parse_visual(token.content) == parts[0]
        ):
            remaining -= 1
            continue
        remaining -= len(parts)
        start, end = token.map
        replacements.append((start, end, "".join(visual_fence(part).lstrip("\n") + "\n" for part in parts)))
    for start, end, replacement in reversed(replacements):
        rows[start:end] = [replacement]
    return "".join(rows)


def complete_lesson_visuals(answer: str, prompt: str, history: Sequence[Mapping[str, Any]] = ()) -> str:
    """Normalize inert model diagrams and supply the reviewed Django example if omitted.

    This uses the same response, with no extra inference or external requests.
    Diagrams for other concepts remain model-generated illustrative content.
    """
    if not answer.strip() or _format_excludes_visual(prompt):
        return answer
    reviewed = _django_requested(prompt, history)
    answer = _normalize_model_visuals(answer, reviewed_django=reviewed)
    if reviewed and not has_visual(answer):
        return answer.rstrip() + visual_fence(django_request_visual())
    return answer
