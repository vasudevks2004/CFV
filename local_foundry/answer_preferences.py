"""Durable answer framing, separate from approved personal memory and tool authority."""

import contextlib
import json
import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from markdown_it import MarkdownIt

MAX_STYLE_TOPIC_CHARS = 12000
MAX_AMBIGUOUS_EXPLANATION_WORDS = 5
MAX_FRAMING_REPLY_WORDS = 60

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
    "How would you like me to explain this?\n\n"
    "- Quick answer\n- Step by step with examples\n"
    "- Detailed lesson with visuals and practice\n\n"
    "You can also describe your preference, or choose Skip to use the default style."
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
    if not isinstance(value, dict) or set(value) - set(DEFAULT_PROFILE) or not set(value) >= _REQUIRED:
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
        with contextlib.suppress(ValueError):
            profile, state = normalize_profile(default), "resolved"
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
        or not store.db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone()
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
                and len(topic) <= MAX_STYLE_TOPIC_CHARS
            ):
                return {"profile": profile, "state": state, "pending_topic": topic}
        except ValueError:
            pass
    # Existing chats retain the old global teaching style for compatibility,
    # without inheriting a new default explicitly intended for future chats.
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


def _instruction_text(prompt: str) -> str:
    # Quoted examples/code are reference material, not a preference declaration.
    lines = []
    fenced = False
    for line in prompt.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and not line.lstrip().startswith(">"):
            lines.append(line)
    text = "\n".join(lines)
    text = re.sub(r'`[^`\n]*`|(?<!\w)"[^"\n]*"|(?<!\w)\'[^\'\n]*\'', " ", text)
    return text.lower().replace("\u2019", "'")


def _negated(text: str, terms: str) -> bool:
    return bool(
        re.search(
            r"\b(?:no|without|skip|avoid|don't|do not)\s+"
            r"(?:(?:use|give|show|include|add|any|more|the|code|illustrative)\s+)*"
            r"(?:" + terms + r")\b",
            text,
        )
    )


def _strict_format(text: str) -> bool:
    return bool(
        re.search(
            r"\b(?:only|just)\b.{0,32}\b(?:json|code|html|csv|xml)\b|"
            r"\b(?:json|code|html|csv|xml)[ -]only\b|"
            r"(?:^|[;:.!?\n,]|\band\b)\s*(?:(?:please|can you|could you|would you)\s+)?"
            r"(?:reply|return|respond|output)\b.{0,40}\b(?:json|html|csv|xml)\b",
            text,
        )
    )


def infer_preferences(prompt: str) -> dict:
    text = _instruction_text(prompt)
    result: dict[str, Any] = {}
    preset = text.strip().rstrip(".!")
    if preset == "quick answer":
        result.update(style="concise", length="brief", examples=False, visuals=False)
    elif preset == "step by step with examples":
        result.update(style="guided", length="normal", examples=True, visuals=True)
    elif preset == "detailed lesson with visuals and practice":
        result.update(style="deep", length="detailed", examples=True, visuals=True)
    if re.search(
        r"\b(?:quick answer|short answer|short and (?:simple|clear)|in a few sentences|"
        r"concise|brief|keep (?:it |this |the answer )?(?:short|brief)|too long|less detail|shorter)\b",
        text,
    ):
        result.update(style="concise", length="brief")
    if re.search(
        r"\b(?:detailed lesson|in depth|in-depth|more detail|thorough|detailed answer|explain in detail)\b",
        text,
    ):
        result.update(style="deep", length="detailed")
    if re.search(
        r"\b(?:step[ -]by[ -]step|explain (?:each|every) line|line[ -]by[ -]line|walk me through)\b", text
    ):
        result.update(style="guided")
    if re.search(r"\b(?:like you do|learn (?:best|better) by doing)\b", text):
        result.update(style="guided", examples=True)
    if re.search(
        (
            "\\b(?:i(?:'m| am) (?:a )?(?:beginner|new)|for (?:a "
            ")?beginner|simple (?:terms|language)|make it simpler|more "
            "simply|explain simply|easy to understand|like i(?:'m| am) "
            "(?:5|five|10|ten))\\b"
        ),
        text,
    ):
        result["level"] = "beginner"
    if re.search(
        (
            "\\b(?:i(?:'m| am) (?:an? )?(?:expert|advanced|experienced)|for "
            "(?:an? )?advanced (?:user|developer))\\b"
        ),
        text,
    ):
        result["level"] = "advanced"
    if _negated(text, r"examples?"):
        result["examples"] = False
    elif re.search(
        (
            "\\b(?:more|with|show|give|include)\\s+(?:me |a |an |one |some "
            ")?(?:code |small |simple |everyday |practical )?examples?\\b"
        ),
        text,
    ):
        result["examples"] = True
    if _negated(text, r"visuals?|diagrams?|flowcharts?"):
        result["visuals"] = False
    elif re.search(
        r"\b(?:with visuals?|show visually|visually|visual flow|flow diagram|include (?:a )?diagram)\b", text
    ):
        result["visuals"] = True
    if _negated(text, r"bullet points|bullets"):
        result["format"] = "paragraphs"
    elif _negated(text, r"(?:short )?paragraphs") or re.search(
        r"\b(?:use|in|with)\s+(?:bullet points|bullets)\b", text
    ):
        result["format"] = "bullets"
    elif re.search(r"\b(?:use|in|with)\s+(?:short )?paragraphs\b", text):
        result["format"] = "paragraphs"
    return result


def _should_ask(prompt: str) -> bool:
    text = _instruction_text(prompt).strip()
    if (
        not text
        or _strict_format(text)
        or infer_preferences(text)
        or re.search(r"\b(?:urgent|emergency|asap|immediately|vs\.?|versus|difference|compare)\b", text)
    ):
        return False
    return bool(
        re.search(
            r"\b(?:teach me|help me (?:learn|understand|prepare)|prepare me for|i want to learn)\b", text
        )
        or (
            text.startswith("explain ")
            and len(text.split()) <= MAX_AMBIGUOUS_EXPLANATION_WORDS
            and not re.search(r"[0-9=+*/]|\(\)", text)
        )
    )


def _framing_reply(text: str) -> bool:
    if len(text.split()) > MAX_FRAMING_REPLY_WORDS:
        return False
    if re.match(r"(?:explain (?:each|every) line|walk me through|step[ -]by[ -]step)\b", text):
        return True
    return not re.match(r"(?:explain|teach|write|create|build|what|how|why|when|where|who|help me)\b", text)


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
        skip = bool(
            re.fullmatch(
                r"(?:skip(?: please| and answer using the default style)?|"
                r"use (?:the )?default(?: style)?|just answer(?: please)?|"
                r"you choose|no preference|any (?:is fine|style is fine))[.!]?",
                text,
            )
        )
        continue_topic = bool(
            re.fullmatch(
                r"(?:please )?(?:continue|answer (?:my |the )?(?:previous|original|last) "
                r"question(?: using (?:this style|these preferences))?)[.!]?",
                text,
            )
        )
        pending = record["pending_topic"]
        if inferred:
            record["profile"].update(inferred)
            record["state"] = "resolved"
        if pending and (skip or continue_topic or ((inferred or strict) and _framing_reply(text))):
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
        elif pending:
            record.update(state="resolved" if inferred else "skipped", pending_topic="")
        elif not strict and record["state"] == "unknown" and _should_ask(prompt):
            record.update(state="asked", pending_topic=prompt[:12000])
            question = QUESTION_TEXT
        profile = dict(record["profile"])
        if strict:
            # A one-off structured-output request must not permanently disable examples/visuals.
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
