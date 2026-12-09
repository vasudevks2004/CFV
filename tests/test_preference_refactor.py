"""Preserve framing decisions and complete prompt bytes across helper extraction."""

import hashlib
from contextlib import closing
from pathlib import Path

import pytest

from local_foundry.answer_preferences import (
    DEFAULT_PROFILE,
    PROFILE_PREFIX,
    get_preferences,
    infer_preferences,
    initial_record,
)
from local_foundry.storage import Store
from local_foundry.teaching import system_prompt


# Public prompt checksums captured from the implementation before this refactor.
@pytest.mark.parametrize(
    "style, profile, expected_digest",
    [
        ("guided", None, 0x2B3800C38FAD0C5B7ED105858040715B37602D27EBEF50F4630805D5FE41E9BC),
        ("concise", None, 0xC610A976BFF61F085D41C5F96C7DAC650B7D6994491F6F13B1E66F94209D8142),
        ("deep", None, 0x506FA19E263916BF56F72C316EDE6B2693E61385DBA364F233FB66844462ED56),
        ("unknown", None, 0x2B3800C38FAD0C5B7ED105858040715B37602D27EBEF50F4630805D5FE41E9BC),
        (
            "guided",
            {
                "style": "guided",
                "length": "brief",
                "level": "beginner",
                "examples": False,
                "visuals": False,
                "format": "bullets",
            },
            0x5A82FA192E78D376429AAB46E818227915E690BCCFC7BE6709DADE1A09F1DFB8,
        ),
        (
            "guided",
            {
                "style": "concise",
                "length": "detailed",
                "level": "advanced",
                "examples": True,
                "visuals": True,
                "format": "paragraphs",
            },
            0x266F022A1DF1B2AA9848D6E7F3B1C50229B42B5C68A1CE4BA0A424DDC72E601C,
        ),
        (
            "guided",
            {
                "style": "deep",
                "length": "normal",
                "level": "general",
                "examples": False,
                "visuals": True,
                "format": "auto",
            },
            0x5DE2B504691BDED26CF2868B07774602C6EE409C26DAF7546768CC5E7BDBC6D0,
        ),
        (
            "guided",
            {
                "style": "guided",
                "length": "detailed",
                "level": "beginner",
                "examples": True,
                "visuals": False,
                "format": "auto",
            },
            0xC077B740D63E46E8412857A0B56D2C926F617549A54B82D88EC555C3D3C5E0E8,
        ),
    ],
)
def test_system_prompts_preserve_their_complete_original_bytes(
    style: str, profile: dict | None, expected_digest: int
) -> None:
    actual = system_prompt(style, profile=profile)
    assert int(hashlib.sha256(actual.encode("utf-8")).hexdigest(), 16) == expected_digest


def test_invalid_default_profile_logs_metadata_without_its_contents(caplog) -> None:
    private_reference = "A private example value must never appear in diagnostics"
    result = initial_record({"private_reference": private_reference})
    assert result == {"profile": DEFAULT_PROFILE, "state": "unknown", "pending_topic": ""}
    assert "preferences.default.invalid" in caplog.text
    assert "error_type=ValueError" in caplog.text
    assert private_reference not in caplog.text


def test_invalid_saved_profile_falls_back_without_logging_chat_data(tmp_path: Path, caplog) -> None:
    private_reference = "A private example value must never appear in diagnostics"
    with closing(Store(tmp_path / "data.sqlite3")) as store:
        identifier = store.conversation("Fixture chat")
        store.set_setting(PROFILE_PREFIX + str(identifier), {"profile": {"unexpected": private_reference}})
        result = get_preferences(store, identifier)
        assert result["profile"] == DEFAULT_PROFILE
        assert result["state"] == "unknown"
    assert "preferences.chat.invalid" in caplog.text
    assert private_reference not in caplog.text


def test_compound_framing_rules_keep_the_existing_precedence() -> None:
    assert infer_preferences("Keep it short, explain every line, more examples, no diagrams") == {
        "style": "guided",
        "length": "brief",
        "examples": True,
        "visuals": False,
    }
