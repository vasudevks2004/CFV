"""Pure bounded HTTP target/header/JSON checks, after authentication."""

import json
import re
from collections.abc import Mapping
from email.message import Message
from typing import cast
from urllib.parse import urlsplit

from local_foundry.phone_models import _APIError

MAX_TARGET_CHARS = 2048
MAX_LENGTH_DIGITS = 10
FIRST_VISIBLE_ASCII = 33
LAST_VISIBLE_ASCII = 126


def values(headers: Message | Mapping[str, str], name: str) -> list[str]:
    if isinstance(headers, Message):
        return cast(list[str], headers.get_all(name, []))
    value = headers.get(name)
    return [] if value is None else [value]


def target(path: str) -> str:
    if (
        not 0 < len(path) <= MAX_TARGET_CHARS
        or not path.startswith("/")
        or path.startswith("//")
        or any(not FIRST_VISIBLE_ASCII <= ord(c) <= LAST_VISIBLE_ASCII for c in path)
        or "%" in path
        or "\\" in path
    ):
        raise _APIError(400, "Use a fixed phone API path.")
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or parts.query or parts.fragment or parts.path != path:
        raise _APIError(400, "Use the fixed phone API paths without a query.")
    return parts.path


def length(headers: Message | Mapping[str, str]) -> int:
    if values(headers, "Transfer-Encoding"):
        raise _APIError(400, "Chunked requests are not supported.")
    lengths = values(headers, "Content-Length")
    if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1," + str(MAX_LENGTH_DIGITS) + "}", lengths[0]):
        raise _APIError(411, "A valid content length is required.")
    return int(lengths[0])


def _object(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError("Non-finite JSON number")


def json_object(raw: bytes) -> dict:
    try:
        data = (
            json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
            if raw
            else {}
        )
    except (ValueError, UnicodeError, RecursionError):
        raise _APIError(400, "The request body is not valid JSON.") from None
    if not isinstance(data, dict):
        raise _APIError(400, "The request body must be a JSON object.")
    return data
