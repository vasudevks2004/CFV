"""Dependency discovery wrappers must not fork the canonical lock files."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("wrapper", "canonical"),
    [
        ("requirements.txt", "requirements.lock"),
        ("requirements-images.txt", "requirements-images.lock"),
    ],
)
def test_discovery_wrapper_points_only_to_canonical_lock(wrapper: str, canonical: str) -> None:
    lines = [
        line.strip()
        for line in (ROOT / wrapper).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert lines == [f"-r {canonical}"]
    assert (ROOT / canonical).is_file()
