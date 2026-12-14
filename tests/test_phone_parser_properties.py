"""Bounded generated inputs for the authenticated HTTP parser."""

import json
from email.message import Message

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from local_foundry.phone_models import _APIError
from local_foundry.phone_parser import MAX_TARGET_CHARS, json_object, length, target

bounded = settings(max_examples=160, derandomize=True, database=None, deadline=None)
json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(min_value=-(2**63), max_value=2**63 - 1)
    | st.text(max_size=30)
    | st.floats(allow_nan=False, allow_infinity=False),
    lambda children: (
        st.lists(children, max_size=5) | st.dictionaries(st.text(max_size=20), children, max_size=5)
    ),
    max_leaves=20,
)


@bounded
@given(st.text(max_size=3000))
def test_target_is_either_rejected_or_an_exact_inert_ascii_path(value):
    try:
        result = target(value)
    except _APIError as error:
        assert error.status == 400
    else:
        assert result == value and 0 < len(result) <= MAX_TARGET_CHARS
        assert result.startswith("/") and not result.startswith("//")
        assert all(33 <= ord(c) <= 126 for c in result)
        assert not any(c in result for c in "?#%\\")


@bounded
@given(st.binary(max_size=4000))
def test_arbitrary_body_bytes_never_escape_as_an_unhandled_parser_error(raw):
    try:
        assert isinstance(json_object(raw), dict)
    except _APIError as error:
        assert error.status == 400
        assert "valid JSON" in error.message or "JSON object" in error.message


@bounded
@given(st.dictionaries(st.text(max_size=20), json_values, max_size=6))
def test_valid_json_objects_round_trip(value):
    raw = json.dumps(value, ensure_ascii=True, allow_nan=False).encode()
    assert json_object(raw) == value


@bounded
@given(st.text(max_size=500))
def test_lengths_accept_only_a_single_bounded_ascii_decimal(value):
    headers = Message()
    headers["Content-Length"] = value
    try:
        parsed = length(headers)
    except _APIError as error:
        assert error.status == 411
    else:
        assert value.isascii() and value.isdecimal() and 1 <= len(value) <= 10
        assert parsed == int(value)


@bounded
@given(st.integers(min_value=0, max_value=32768), st.integers(min_value=0, max_value=32768))
def test_duplicate_framing_headers_are_rejected_even_when_equal(first, second):
    headers = Message()
    headers["Content-Length"] = str(first)
    headers["Content-Length"] = str(second)
    with pytest.raises(_APIError, match="valid content length"):
        length(headers)


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', b'{"x":{"a":1,"a":2}}', b'{"x":NaN}', b'{"x":Infinity}'])
def test_ambiguous_or_nonstandard_json_is_rejected(raw):
    with pytest.raises(_APIError, match="valid JSON"):
        json_object(raw)


@pytest.mark.parametrize("encoding", ["chunked", "", "identity"])
def test_transfer_encoding_is_rejected_before_a_body_read(encoding):
    headers = Message()
    headers["Transfer-Encoding"] = encoding
    headers["Content-Length"] = "5"
    with pytest.raises(_APIError, match="Chunked"):
        length(headers)
