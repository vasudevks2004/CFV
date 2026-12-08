import shutil

from local_foundry.config import ROOT
from local_foundry.events import Cancellation
from local_foundry.security import Approvals, FolderPolicy
from local_foundry.tools import Registry


def test_registry_exposes_controlled_checks_and_real_browser(tmp_path):
    shutil.copytree(ROOT / "templates/portfolio", tmp_path / "site")
    registry = Registry(FolderPolicy([tmp_path]), Approvals(), Cancellation())
    assert "ui_tree" in registry.tools
    result = registry.dispatch(
        {"tool": "run_check", "arguments": {"path": "site", "check": "js_syntax"}}, source="model"
    )
    assert result["passed"]
    result = registry.dispatch(
        {
            "tool": "browser_check",
            "arguments": {
                "path": "site",
                "checks": [{"selector": "#theme-toggle", "action": "click", "expected_text": "Dark theme"}],
            },
        },
        source="model",
    )
    assert result["passed"], result
    assert (tmp_path / "site/index.html").exists()


def test_type_checker_cannot_follow_escaped_require_outside_project(tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "app.js").write_text('const x = req\\u0075ire("../../private.js");')
    registry = Registry(FolderPolicy([tmp_path]), Approvals(), Cancellation())
    result = registry.dispatch(
        {"tool": "run_check", "arguments": {"path": "site", "check": "js_types"}}, source="model"
    )
    assert not result["passed"]
    assert "escaped identifiers" in result["output"]
