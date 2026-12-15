"""Byte-for-byte Citrus Noir desktop and Assistants theme snapshots."""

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
            "3fa9b7cd29e0e1234661ed4187909bc6481721a45b9e6e8f3017641f0b4ccace",
        ),
        (
            "light",
            None,
            "C:/characterized/theme assets",
            "96cea4394895a917547c76bf67f257531fdd4add995ee656e1e724e6a69fec24",
        ),
        (
            "dark",
            "#ffd54f",
            "C:/characterized/theme assets",
            "3fc31dc61136e546152e4eb9e9af5711f6283142617e25e3366f7e5cf2dad388",
        ),
        (
            "light",
            "#ffd54f",
            "C:/characterized/theme assets",
            "f616a6c68d27bad7dee1ecf88ae5c98dcfb88e067708f994f040db3ce29902b8",
        ),
        (
            "dark",
            "#ffffff",
            "relative/assets",
            "5a7269878a5e02e0c9887b48256cbaa15f99c122ccb9fc7faaab603535d811e9",
        ),
        (
            "light",
            "#000000",
            "relative/assets",
            "5792f0ff897b32ed23b7479e28f4f63688048948c6ea8ce153eecd4b4e5c138c",
        ),
        (
            "dark",
            "#27b8a9",
            "relative/assets",
            "08fc65d3df79a58a1574e1c8841d1b2d611342b1ae76bd2f6a28e238b5f1bb3a",
        ),
        (
            "light",
            "not-a-color",
            "relative/assets",
            "a457fd2dffc25bc011b5a30c23488ebe77ff2dd720580551fca8c0888f1c7a66",
        ),
    ],
)
def test_stylesheet_matches_citrus_snapshot(mode, accent, assets, digest, monkeypatch):
    monkeypatch.setattr(theme, "ASSETS", Path(assets))
    output = theme.stylesheet(mode, accent)
    assert hashlib.sha256(output.encode()).hexdigest() == digest
