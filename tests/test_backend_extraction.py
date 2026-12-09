"""Contracts for extracted services, without opening a display or contacting apps."""

import json
import logging
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from local_foundry import plugin_operations, release_shortcuts, release_update
from local_foundry.plugin_catalog import _Credentials
from local_foundry.storage import Store

REQUESTS = json.loads((Path(__file__).parent / "fixtures/plugin-requests.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("baseline", REQUESTS, ids=lambda baseline: baseline["provider"])
def test_fixed_provider_requests_match_original_operations(baseline):
    credentials = _Credentials("", "https://fixtureproject.supabase.co/rest/v1/items", "")
    assert list(plugin_operations.identity_request(baseline["provider"], credentials)) == baseline["identity"]
    assert list(plugin_operations.read_request(baseline["provider"], credentials)) == baseline["read"]


def test_backup_keeps_the_public_validation_hook(tmp_path, monkeypatch):
    store = Store(tmp_path / "profile.sqlite3")
    checked = []
    validate = store.validate_backup

    def observed(path):
        checked.append(path)
        return validate(path)

    monkeypatch.setattr(store, "validate_backup", observed)
    target = tmp_path / "backups/copy.sqlite3"
    try:
        assert store.backup(target) == target.resolve()
        assert len(checked) == 1
        assert checked[0].parent == target.parent
        assert store.validate_backup(target)["ok"]
    finally:
        store.close()


def test_store_initialization_failure_closes_the_allocated_connection(tmp_path, monkeypatch):
    connections = []

    def failed(self, _path):
        self.db = sqlite3.connect(":memory:")
        connections.append(self.db)
        raise LookupError("Controlled initialization failure")

    monkeypatch.setattr(Store, "_initialize", failed)
    with pytest.raises(LookupError, match="Controlled initialization failure"):
        Store(tmp_path / "profile.sqlite3")
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        connections[0].execute("SELECT 1")


def test_setup_boundary_logs_metadata_and_surfaces_no_unexpected_error_contents(
    tmp_path, monkeypatch, caplog, capsys
):
    def unexpected(*_args):
        raise RuntimeError("Never log this fixture credential or chat text")

    monkeypatch.setattr(release_update, "install_release", unexpected)
    result = tmp_path / "result.json"
    with caplog.at_level(logging.ERROR, logger="naadan.ai.diagnostics"):
        assert release_update.setup_main(["--package", "inert.zip", "--result", str(result), "--quiet"]) == 1
    receipt = json.loads(result.read_text())
    assert not receipt["ok"]
    assert "fixture credential" not in receipt["error"]
    assert "fixture credential" not in caplog.text + capsys.readouterr().out
    assert "event=release.setup error_type=RuntimeError" in caplog.text


def test_setup_boundary_retains_actionable_expected_validation_failure(monkeypatch, capsys):
    def invalid(*_args):
        raise ValueError("Release signature verification failed. Nothing was installed.")

    monkeypatch.setattr(release_update, "install_release", invalid)
    assert release_update.setup_main(["--package", "inert.zip", "--quiet"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["error"] == "Release signature verification failed. Nothing was installed."


def test_missing_owned_login_entry_is_logged_without_enabling_one(monkeypatch, caplog):
    def absent(*_args):
        raise FileNotFoundError("Controlled missing key")

    registry = SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=2, KEY_SET_VALUE=4, OpenKey=absent)
    monkeypatch.setitem(sys.modules, "winreg", registry)
    with caplog.at_level(logging.DEBUG, logger="local_foundry.release_shortcuts"):
        release_shortcuts._retarget_login(Path("inert.exe"), Path("installed"), lambda *_: None)
    assert "No existing owned login entry" in caplog.text
