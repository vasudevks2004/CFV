"""Durable answer framing, separate from approved personal memory and tool authority."""

import json
import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from markdown_it import MarkdownIt

from local_foundry.answer_style_inference import (
    MAX_AMBIGUOUS_EXPLANATION_WORDS as MAX_AMBIGUOUS_EXPLANATION_WORDS,  # noqa: PLC0414
)
from local_foundry.answer_style_inference import (
    MAX_FRAMING_REPLY_WORDS as MAX_FRAMING_REPLY_WORDS,  # noqa: PLC0414
)
from local_foundry.answer_style_inference import (
    _framing_reply,
    _instruction_text,
    _should_ask,
    _strict_format,
    infer_preferences,
    language_reply,
)
from local_foundry.diagnostics import log_unexpected

MAX_STYLE_TOPIC_CHARS = 12000
if TYPE_CHECKING:
    from local_foundry.storage import Store
DEFAULT_KEY = "answer_preferences:default"
PROFILE_PREFIX = "answer_preferences:chat:"
DEFAULT_PROFILE = {
    "style": "guided",
    "length": "normal",
    "level": "general",
    "examples": True,
    "visuals": True,
    "format": "auto",
}
QUESTION_TEXT = (
    "How would you like me to explain this?\n"
    "\n"
    "- Quick answer\n"
    "- Step by step with examples\n"
    "- Detailed lesson with visuals and practice\n"
    "\n"
    "You can also describe your preference, or choose Skip to use the "
    "default style."
)
PREFERENCE_CHOICES = (
    "Quick answer",
    "Step by step with examples",
    "Detailed lesson with visuals and practice",
    "Skip and answer using the default style",
)
_ENUMS = {
    "style": {"concise", "guided", "deep"},
    "length": {"brief", "normal", "detailed"},
    "level": {"beginner", "general", "advanced"},
    "format": {"auto", "bullets", "paragraphs"},
}
_REQUIRED = {"style", "length", "level", "examples", "visuals"}
_MARKDOWN = MarkdownIt("commonmark")


def normalize_profile(value: object, base: dict | None = None) -> dict:
    if not isinstance(value, dict) or set(value) - set(DEFAULT_PROFILE) or (not set(value) >= _REQUIRED):
        raise ValueError("Choose valid answer preferences.")
    result = dict(DEFAULT_PROFILE if base is None else base)
    for key, choices in _ENUMS.items():
        if key in value:
            if not isinstance(value[key], str) or value[key] not in choices:
                raise ValueError("Choose valid answer preferences.")
            result[key] = value[key]
    for key in ("examples", "visuals"):
        if type(value[key]) is not bool:
            raise ValueError("Choose valid answer preferences.")
        result[key] = value[key]
    return result


def initial_record(default: object = None, legacy_style: object = None) -> dict:
    profile = dict(DEFAULT_PROFILE)
    state = "unknown"
    if default is not None:
        try:
            profile, state = (normalize_profile(default), "resolved")
        except ValueError as error:
            log_unexpected("preferences.default.invalid", error)
    elif isinstance(legacy_style, str) and legacy_style in {"concise", "guided", "deep"}:
        profile["style"] = legacy_style
        profile["length"] = {"concise": "brief", "guided": "normal", "deep": "detailed"}[legacy_style]
        state = "resolved"
    return {"profile": profile, "state": state, "pending_topic": ""}


def _key(conversation_id: int) -> str:
    return PROFILE_PREFIX + str(conversation_id)


def _record(store: "Store", conversation_id: int) -> dict:
    if (
        type(conversation_id) is not int
        or not 0 < conversation_id < 2**63
        or (not store.db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone())
    ):
        raise LookupError("This conversation was not found.")
    saved = store.setting(_key(conversation_id))
    if isinstance(saved, dict):
        try:
            profile = normalize_profile(saved.get("profile"))
            state = saved.get("state")
            topic = saved.get("pending_topic", "")
            if (
                state in {"unknown", "asked", "resolved", "skipped"}
                and isinstance(topic, str)
                and (len(topic) <= MAX_STYLE_TOPIC_CHARS)
            ):
                return {"profile": profile, "state": state, "pending_topic": topic}
        except ValueError as error:
            log_unexpected("preferences.chat.invalid", error)
    return initial_record(legacy_style=store.setting("explanation_style"))


def _write(store: "Store", conversation_id: int, record: dict) -> None:
    store.db.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (_key(conversation_id), json.dumps(record))
    )


def _public(conversation_id: int | None, record: dict) -> dict:
    return {
        "conversation_id": conversation_id,
        "profile": dict(record["profile"]),
        "state": record["state"],
        "pending_question": record["state"] == "asked",
    }


def get_preferences(store: "Store", conversation_id: int | None = None) -> dict:
    with store.lock:
        record = (
            _record(store, conversation_id)
            if conversation_id is not None
            else initial_record(store.setting(DEFAULT_KEY), store.setting("explanation_style"))
        )
        return _public(conversation_id, record)


def set_preferences(
    store: "Store", conversation_id: int | None, profile: object, use_for_new_chats: bool = False
) -> dict:
    if type(use_for_new_chats) is not bool:
        raise ValueError("Choose whether these preferences apply to new chats.")
    with store.lock, store.db:
        record = (
            _record(store, conversation_id)
            if conversation_id is not None
            else initial_record(store.setting(DEFAULT_KEY), store.setting("explanation_style"))
        )
        selected = normalize_profile(profile, record["profile"])
        if conversation_id is None:
            cursor = store.db.execute("INSERT INTO conversations(title) VALUES(?)", ("New conversation",))
            assert cursor.lastrowid is not None  # noqa: S101 -- SQLite INSERT invariant.
            conversation_id = cursor.lastrowid
        record.update(profile=selected, state="resolved")
        _write(store, conversation_id, record)
        if use_for_new_chats:
            store.db.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (DEFAULT_KEY, json.dumps(selected))
            )
        return _public(conversation_id, record)


def _continuation_flags(text: str) -> tuple[bool, bool]:
    skip = bool(
        re.fullmatch(
            (
                "(?:skip(?: please| and answer using the default style)?|use "
                "(?:the )?default(?: style)?|just answer(?: please)?|you "
                "choose|no preference|any (?:is fine|style is fine))[.!]?"
            ),
            text,
        )
    )
    continue_topic = bool(
        re.fullmatch(
            (
                "(?:please )?(?:continue|answer (?:my |the "
                ")?(?:previous|original|last) question(?: using (?:this "
                "style|these preferences))?)[.!]?"
            ),
            text,
        )
    )
    return (skip, continue_topic)


def prepare_chat(
    store: "Store", conversation_id: int, prompt: str, history: Sequence[Mapping[str, Any]]
) -> dict:
    messages = [deepcopy(dict(message)) for message in history]
    text = _instruction_text(prompt).strip()
    effective = prompt
    question = None
    with store.lock, store.db:
        record = _record(store, conversation_id)
        inferred = infer_preferences(prompt)
        strict = _strict_format(text)
        skip, continue_topic = _continuation_flags(text)
        pending = record["pending_topic"]
        if inferred:
            record["profile"].update(inferred)
            record["state"] = "resolved"
        language = language_reply(text)
        if pending and (
            skip or continue_topic or language or ((inferred or strict) and _framing_reply(text))
        ):
            effective = pending
            messages.append(
                {
                    "role": "user",
                    "content": "Please answer my earlier question now: "
                    + pending
                    + "\nMy latest framing instruction: "
                    + prompt,
                }
            )
            record["pending_topic"] = ""
            if skip:
                record["state"] = "skipped"
            elif language:
                record["state"] = "resolved"
        elif pending:
            record.update(state="resolved" if inferred else "skipped", pending_topic="")
        elif not strict and record["state"] == "unknown" and _should_ask(prompt):
            record.update(state="asked", pending_topic=prompt[:12000])
            question = QUESTION_TEXT
        profile = dict(record["profile"])
        if strict:
            profile.update(examples=False, visuals=False)
        _write(store, conversation_id, record)
    return {"question": question, "profile": profile, "effective_prompt": effective, "messages": messages}


def finish_chat_answer(answer: str, prompt: str, history: Sequence[Mapping[str, Any]], profile: dict) -> str:
    from local_foundry.lesson_visuals import complete_lesson_visuals, parse_visual

    if profile.get("visuals", True):
        return complete_lesson_visuals(answer, prompt, history)
    rows = answer.splitlines(keepends=True)
    replacements: list[tuple[int, int, str]] = []
    for token in _MARKDOWN.parse(answer):
        if token.type != "fence" or token.info.strip() != "naadan-visual" or token.map is None:
            continue
        spec = parse_visual(token.content)
        if spec is None:
            continue
        if _strict_format(_instruction_text(prompt)):
            replacement = "```json\n" + token.content.rstrip() + "\n```\n"
        else:
            replacement = (
                spec["title"]
                + "\n\n"
                + "\n".join(
                    flow["title"]
                    + ": "
                    + " → ".join(flow["steps"])
                    + (". " + flow["note"] if flow["note"] else "")
                    for flow in spec["flows"]
                )
                + "\n"
            )
        replacements.append((token.map[0], token.map[1], replacement))
    for start, end, replacement in reversed(replacements):
        rows[start:end] = [replacement]
    return "".join(rows)
