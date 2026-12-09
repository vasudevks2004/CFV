"""Byte-for-byte stylesheet baselines captured before extracting the QSS data."""

import hashlib
from pathlib import Path

import pytest

from local_foundry import theme


@pytest.mark.parametrize(
    "mode,accent,assets,digest",
    [
        (
            "dark",
            None,
            "C:/characterized/theme assets",
            "ac5413144e263cfa1ff7df677008f4082f94fb7556258eb9419a993654e30300",
        ),
        (
            "light",
            None,
            "C:/characterized/theme assets",
            "548f832cc828ad8e316cefb9ba14b03c1628efc61decc9a406469d65ce5a9852",
        ),
        (
            "dark",
            "#ffd54f",
            "C:/characterized/theme assets",
            "d02d68f8fbb559cb497a9e4a90a0698bcb77529ee11eb5ea883fd1e031da5044",
        ),
        (
            "light",
            "#ffd54f",
            "C:/characterized/theme assets",
            "c5afd93eb85f68b1a8762a4e0ba1b463daae2556e8b726b8163271d4ca3fe503",
        ),
        (
            "dark",
            "#ffffff",
            "relative/assets",
            "83891e2eb9e07e1c324c2d7f7196618e380040ea1419399e09d7442aafe81e58",
        ),
        (
            "light",
            "#000000",
            "relative/assets",
            "f97ef03e1078f7d50c9786fa7b777f889e5412fa9a0d1f86ecfd93b3e7439cef",
        ),
        (
            "dark",
            "#27b8a9",
            "relative/assets",
            "dcec9d5d085ff3627a19532379ea3bc24a4c1e8868a7581e1bbd500de81ada34",
        ),
        (
            "light",
            "not-a-color",
            "relative/assets",
            "e6b9b48856ea550c7490b78833ff5cb721ad6fe0cefdaf0f17fb48c74798ccd5",
        ),
    ],
)
def test_stylesheet_matches_original_output(mode, accent, assets, digest, monkeypatch):
    monkeypatch.setattr(theme, "ASSETS", Path(assets))
    output = theme.stylesheet(mode, accent)
    assert hashlib.sha256(output.encode()).hexdigest() == digest
