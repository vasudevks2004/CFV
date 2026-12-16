"""Main app's copied STARK domain rejects anything outside the exact allowlist."""

from unittest.mock import Mock

import pytest

from local_foundry.security import Approvals, PolicyError
from local_foundry.stark_automation import StarkAutomation, approval_details
from local_foundry.ui.adapters import stark_actions


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("open Notepad", ("app", "notepad")),
        ("open notpad", ("app", "notepad")),
        ("OPEN CALCULATOR", ("app", "calculator")),
        ("open Google", ("google", "")),
        ("open my project in Antygravity", ("editor", "")),
        ("create hello world project my-project", ("project", "my-project")),
        ("Build my personal website", ("portfolio", "")),
    ],
)
def test_exact_main_commands_are_classified_without_any_side_effect(monkeypatch, text, parsed):
    guard = Mock(side_effect=AssertionError("Recognition must not check the Windows session"))
    monkeypatch.setattr(stark_actions, "interactive_stark", guard)
    assert stark_actions.parse_exact(text) == parsed
    assert stark_actions.recognizes(text)
    guard.assert_not_called()


@pytest.mark.parametrize(
    "text",
    [
        "open PowerShell",
        "open Google Maps",
        "open notepad & shutdown",
        "How do I open Notepad?",
        "Don't open Notepad",
        '"open Notepad"',
        "Yesterday I said open Notepad",
        "build my personal website and publish it",
        "open my project in SomeEditor",
        "create hello world project ../outside",
    ],
)
def test_unrecognized_text_never_routes_to_automation(text):
    assert stark_actions.parse_exact(text) is None
    assert stark_actions.handle_exact(None, text, None) is None


@pytest.mark.parametrize(
    "text",
    [
        "open notpad",
        "open Google",
        "open my project in Antygravity",
        "create hello world project local-demo",
        "Create a portfolio website for me",
    ],
)
def test_locked_console_blocks_all_recognized_actions_before_any_ui(text, monkeypatch, tmp_path):
    guard = Mock(return_value=False)
    monkeypatch.setattr(stark_actions, "interactive_stark", guard)
    for handler in ("_google", "_project", "_portfolio"):
        monkeypatch.setattr(stark_actions, handler, Mock(side_effect=AssertionError(handler)))
    monkeypatch.setattr(
        stark_actions.stark_editor, "pick_and_offer", Mock(side_effect=AssertionError("editor"))
    )
    assert "requires an unlocked local desktop on STARK" in stark_actions.handle_exact(None, text, tmp_path)
    guard.assert_called_once()


def test_one_use_grant_cannot_change_targets_or_launch_twice():
    approvals = Approvals()
    launch = Mock()
    audit = Mock()
    actions = StarkAutomation(approvals, interactive_stark=lambda: True, launch_app=launch, audit=audit)
    token = approvals.issue("stark.open_app", approval_details("calculator"))
    with pytest.raises(PolicyError):
        actions.open_app("notepad", token)
    launch.assert_not_called()
    token = approvals.issue("stark.open_app", approval_details("notepad"))
    actions.open_app("notepad", token)
    with pytest.raises(PolicyError):
        actions.open_app("notepad", token)
    launch.assert_called_once_with("notepad")
