"""Local Preview uses a separate profile and cannot service the regular installation."""

from threading import Event

import pytest
from PySide6.QtWidgets import QPushButton

from local_foundry import config, preview
from local_foundry.app import Window
from local_foundry.app_paths import data_home
from local_foundry.config import Config
from local_foundry.desktop_lifecycle import SingleInstance
from local_foundry.ui import build_pages
from local_foundry.ui.adapters import settings


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    production = tmp_path / "regular"
    monkeypatch.setenv("NAADAN_DATA_DIR", str(production))
    monkeypatch.setenv("FOUNDRY_OLLAMA_URL", "http://127.0.0.1:18483")
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:18483")
    monkeypatch.setattr(preview, "_active", Event())
    monkeypatch.setattr(preview, "_local_data", lambda: tmp_path)
    monkeypatch.setattr(config, "ROOT", tmp_path / "old")
    return production


def test_preview_never_copies_legacy_chat_or_identity(isolated, tmp_path, qtbot):
    old = config.ROOT / "data"
    (old / "mobile").mkdir(parents=True)
    (old / "foundry.sqlite3").write_bytes(b"not a database")
    (old / "mobile/identity.dpapi").write_bytes(b"test")
    assert not preview.active() and data_home() == isolated
    preview.activate()
    cfg = Config()
    assert cfg.home == tmp_path / preview.TITLE / "Profile"
    assert cfg.ollama_url == "http://127.0.0.1:11434"
    assert SingleInstance(isolated).name != SingleInstance(cfg.home).name
    cfg.prepare()
    assert cfg.project_root == cfg.home / "projects"
    assert not (cfg.home / "foundry.sqlite3").exists()
    assert not (cfg.home / "mobile").exists() and not isolated.exists()
    assert (old / "mobile/identity.dpapi").read_bytes() == b"test"


def test_preview_refuses_redirected_profile(monkeypatch, isolated):
    monkeypatch.setattr(preview.Path, "is_junction", lambda path: path.name == "connections")
    with pytest.raises(OSError, match="redirected"):
        preview.activate()
    assert not preview.active() and data_home() == isolated


def test_preview_avoids_login_and_release_actions(isolated, qtbot, monkeypatch):
    def forbidden(*args):
        pytest.fail("Preview must not manage the regular app")

    preview.activate()
    for name in ("refresh_models", "poll_telemetry", "restore_phone_access"):
        monkeypatch.setattr(Window, name, lambda self: None)
    monkeypatch.setattr(build_pages, "login_start_enabled", forbidden)
    monkeypatch.setattr(settings, "set_login_start", forbidden)
    window = Window()
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(40)
    assert window.login_toggle.isHidden() and not window.activation_timer.isActive()
    assert "Separate chats" in window.running_version.text()
    labels = {button.text() for button in window.advanced_settings.findChildren(QPushButton)}
    assert "Install a verified update…" not in labels
    assert "Return to the previous app version…" not in labels
    window.change_login_start(True)
    window.check_installed_update()
    window.install_update()
    window.rollback_update()
    window.apply_release(None)
    assert not window._activation_busy and not window.worker and not isolated.exists()
    assert window.call_button.isVisible() and window.nav.item(8).text() == "Dot"
    window.close()
