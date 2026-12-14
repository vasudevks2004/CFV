"""Bounded generated paths exercise containment without accessing a network share."""

from pathlib import Path
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from local_foundry.security import FolderPolicy, PolicyError

PROPERTY = settings(max_examples=120, derandomize=True, database=None, deadline=None)
SEGMENT = st.from_regex(r"[a-z][a-z0-9_-]{0,12}", fullmatch=True).map(lambda value: "item_" + value)
PARTS = st.lists(SEGMENT, min_size=1, max_size=5)
PROTECTED = st.sampled_from([".git", ".venv", ".env", ".ssh"])
DEVICES = st.sampled_from(
    ["CON", "PRN", "AUX", "NUL"] + [prefix + digit for prefix in ("COM", "LPT") for digit in "0123456789¹²³"]
)


@pytest.fixture(scope="module")
def allowed_root(tmp_path_factory):
    # The module fixture is read-only throughout generated examples.
    root = tmp_path_factory.mktemp("folder-policy-properties") / "allowed"
    root.mkdir()
    return root.resolve()


@PROPERTY
@given(parts=PARTS)
def test_safe_relative_paths_are_contained_and_idempotent(allowed_root, parts):
    policy = FolderPolicy([allowed_root])
    relative = Path(*parts) / "file.txt"
    result = policy.path(relative)
    assert result == allowed_root / relative
    assert result.is_relative_to(allowed_root)
    assert policy.path(result) == result


@PROPERTY
@given(parts=PARTS, depth=st.integers(min_value=1, max_value=8))
def test_parent_traversal_cannot_escape_the_allowlist(allowed_root, parts, depth):
    policy = FolderPolicy([allowed_root])
    value = Path(*([".."] * depth), *parts, "file.txt")
    with pytest.raises(PolicyError):
        policy.path(value)


@PROPERTY
@given(parts=PARTS)
def test_sibling_with_the_same_path_prefix_is_not_inside_the_root(allowed_root, parts):
    policy = FolderPolicy([allowed_root])
    outside = allowed_root.with_name(allowed_root.name + "-outside") / Path(*parts)
    with pytest.raises(PolicyError):
        policy.path(outside)


@PROPERTY
@given(parts=PARTS, protected=PROTECTED, upper=st.booleans())
def test_protected_metadata_components_are_rejected_at_any_depth(allowed_root, parts, protected, upper):
    name = protected.upper() if upper else protected
    with pytest.raises(PolicyError):
        FolderPolicy([allowed_root]).path(Path(*parts) / name / "file.txt")


@PROPERTY
@given(device=DEVICES, extension=st.sampled_from(["", ".txt", ".data.backup"]), lower=st.booleans())
def test_windows_device_names_include_superscript_digits(allowed_root, device, extension, lower):
    name = device.lower() if lower else device
    with pytest.raises((PolicyError, OSError, ValueError)):
        FolderPolicy([allowed_root]).path("nested/" + name + extension)


@PROPERTY
@given(name=SEGMENT, suffix=st.sampled_from([".", " ", ":stream"]))
def test_ambiguous_windows_names_and_alternate_streams_are_rejected(allowed_root, name, suffix):
    with pytest.raises((PolicyError, OSError, ValueError)):
        FolderPolicy([allowed_root]).path("nested/" + name + suffix)


@PROPERTY
@given(value=st.text(max_size=100))
def test_arbitrary_relative_text_is_rejected_or_returns_a_safe_canonical_path(allowed_root, value):
    # Prefixing prevents generated UNC names from initiating network filesystem access.
    policy = FolderPolicy([allowed_root])
    try:
        result = policy.path("generated/" + value)
    except (PolicyError, ValueError, OSError):
        return
    assert result.is_absolute() and result.is_relative_to(allowed_root)
    assert policy.path(result) == result
    parts = result.relative_to(allowed_root).parts
    assert all(part.casefold() not in {".git", ".venv", ".env", ".ssh"} for part in parts)
    assert all(":" not in part and not part.endswith((".", " ")) for part in parts)


@PROPERTY
@given(parts=PARTS, junction=st.booleans())
def test_a_link_or_junction_in_any_ancestor_is_rejected(allowed_root, parts, junction):
    # Fake only reparse metadata; no Windows symlink privilege is needed.
    linked = allowed_root / parts[0]
    path_type = type(linked)
    attribute = "is_junction" if junction else "is_symlink"
    with (
        patch.object(path_type, attribute, lambda self: self == linked, create=True),
        pytest.raises(PolicyError),
    ):
        FolderPolicy([allowed_root]).path(Path(*parts) / "file.txt")
