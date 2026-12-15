"Pure answer-instruction recognition; quoted material remains inert reference data."

import re
from typing import Any

MAX_AMBIGUOUS_EXPLANATION_WORDS = 5

MAX_FRAMING_REPLY_WORDS = 60


def _preset_preferences(preset: str, result: dict[str, Any]) -> None:
    if preset == "quick answer":
        result.update(style="concise", length="brief", examples=False, visuals=False)
    elif preset == "step by step with examples":
        result.update(style="guided", length="normal", examples=True, visuals=True)
    elif preset == "detailed lesson with visuals and practice":
        result.update(style="deep", length="detailed", examples=True, visuals=True)


def _style_preferences(text: str, result: dict[str, Any]) -> None:
    if re.search(
        (
            "\\b(?:quick answer|short answer|short and (?:simple|clear)|in a "
            "few sentences|concise|brief|keep (?:it |this |the answer "
            ")?(?:short|brief)|too long|less detail|shorter)\\b"
        ),
        text,
    ):
        result.update(style="concise", length="brief")
    if re.search(
        "\\b(?:detailed lesson|in depth|in-depth|more detail|thorough|detailed answer|explain in detail)\\b",
        text,
    ):
        result.update(style="deep", length="detailed")
    if re.search(
        "\\b(?:step[ -]by[ -]step|explain (?:each|every) line|line[ -]by[ -]line|walk me through)\\b", text
    ):
        result.update(style="guided")
    if re.search("\\b(?:like you do|learn (?:best|better) by doing)\\b", text):
        result.update(style="guided", examples=True)


def _experience_preferences(text: str, result: dict[str, Any]) -> None:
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


def _example_preferences(text: str, result: dict[str, Any]) -> None:
    if _negated(text, "examples?"):
        result["examples"] = False
    elif re.search(
        (
            "\\b(?:more|with|show|give|include)\\s+(?:me |a |an |one |some "
            ")?(?:code |small |simple |everyday |practical )?examples?\\b"
        ),
        text,
    ):
        result["examples"] = True
    if _negated(text, "visuals?|diagrams?|flowcharts?"):
        result["visuals"] = False
    elif re.search(
        "\\b(?:with visuals?|show visually|visually|visual flow|flow diagram|include (?:a )?diagram)\\b", text
    ):
        result["visuals"] = True


def _format_preferences(text: str, result: dict[str, Any]) -> None:
    if _negated(text, "bullet points|bullets"):
        result["format"] = "paragraphs"
    elif _negated(text, "(?:short )?paragraphs") or re.search(
        "\\b(?:use|in|with)\\s+(?:bullet points|bullets)\\b", text
    ):
        result["format"] = "bullets"
    elif re.search("\\b(?:use|in|with)\\s+(?:short )?paragraphs\\b", text):
        result["format"] = "paragraphs"


def _instruction_text(prompt: str) -> str:
    lines = []
    fenced = False
    for line in prompt.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced and (not line.lstrip().startswith(">")):
            lines.append(line)
    text = "\n".join(lines)
    text = re.sub("`[^`\\n]*`|(?<!\\w)\"[^\"\\n]*\"|(?<!\\w)\\'[^\\'\\n]*\\'", " ", text)
    return text.lower().replace("’", "'")


def _negated(text: str, terms: str) -> bool:
    return bool(
        re.search(
            (
                "\\b(?:no|without|skip|avoid|don't|do "
                "not)\\s+(?:(?:use|give|show|include|add|any|more|the|code|illustra"
                "tive)\\s+)*(?:"
            )
            + terms
            + ")\\b",
            text,
        )
    )


def _strict_format(text: str) -> bool:
    return bool(
        re.search(
            (
                "\\b(?:only|just)\\b.{0,32}\\b(?:json|code|html|csv|xml)\\b|\\b(?:json|"
                "code|html|csv|xml)[ -]only\\b|(?:^|[;:.!?\\n,]|\\band\\b)\\s*(?:(?:ple"
                "ase|can you|could you|would you)\\s+)?(?:reply|return|respond|outp"
                "ut)\\b.{0,40}\\b(?:json|html|csv|xml)\\b"
            ),
            text,
        )
    )


def infer_preferences(prompt: str) -> dict:
    text = _instruction_text(prompt)
    result: dict[str, Any] = {}
    preset = text.strip().rstrip(".!")
    _preset_preferences(preset, result)
    _style_preferences(text, result)
    _experience_preferences(text, result)
    _example_preferences(text, result)
    _format_preferences(text, result)
    return result


def _should_ask(prompt: str) -> bool:
    text = _instruction_text(prompt).strip()
    if (
        not text
        or _strict_format(text)
        or infer_preferences(text)
        or re.search(
            r"\b(?:this|that|it|again|instead|previous|last|above|in (?:malayalam|english))\b"
            r"|[\u0d00-\u0d7f]",
            text,
        )
        or re.search("\\b(?:urgent|emergency|asap|immediately|vs\\.?|versus|difference|compare)\\b", text)
    ):
        return False
    return bool(
        re.search(
            "\\b(?:teach me|help me (?:learn|understand|prepare)|prepare me for|i want to learn)\\b", text
        )
        or (
            text.startswith("explain ")
            and len(text.split()) <= MAX_AMBIGUOUS_EXPLANATION_WORDS
            and (not re.search("[0-9=+*/]|\\(\\)", text))
        )
    )


def _framing_reply(text: str) -> bool:
    if len(text.split()) > MAX_FRAMING_REPLY_WORDS:
        return False
    if re.match("(?:explain (?:each|every) line|walk me through|step[ -]by[ -]step)\\b", text):
        return True
    return not re.match("(?:explain|teach|write|create|build|what|how|why|when|where|who|help me)\\b", text)


def language_reply(text: str) -> bool:
    """A request for a particular language can also resolve a pending style question."""
    return bool(
        re.fullmatch(
            r"(?:please )?(?:(?:reply|answer|explain)(?: it)? )?(?:in )?"
            r"(?:english|malayalam|മലയാളത്തിൽ|ഇംഗ്ലീഷിൽ)(?: only| please| pls)?[.!?]?",
            text,
        )
    )
