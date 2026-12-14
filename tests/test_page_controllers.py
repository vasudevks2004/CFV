"""Exercise page decisions, approval guards and failure ordering without a display."""

import json
import sqlite3
import subprocess
import sys
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import ValidationError

from local_foundry.automation import Recipes
from local_foundry.config import Config
from local_foundry.controllers.memory import MemoryController
from local_foundry.controllers.recipes import RecipeController
from local_foundry.controllers.settings import SettingsController
from local_foundry.security import Approvals
from local_foundry.storage import Store


@pytest.fixture
def store(tmp_path):
    result = Store(tmp_path / "profile.sqlite3")
    yield result
    result.close()


def test_controller_imports_load_no_qt_widgets_or_display_libraries():
    code = """
import importlib
import json
import sys
sys.path.insert(0, sys.argv[1])
for name in ('settings', 'memory', 'recipes'):
    importlib.import_module('local_foundry.controllers.' + name)
print(json.dumps([name for name in sys.modules if name.startswith('PySide6')]))
"""
    root = Path(__file__).resolve().parents[1]
    # Fixed interpreter and test source, with only the local checkout path supplied.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", code, str(root)], capture_output=True, text=True, check=True, timeout=20
    )
    assert json.loads(result.stdout) == []


def test_model_config_updates_only_after_setting_is_persisted(store, monkeypatch):
    config = Config(model="original-model")
    controller = SettingsController(config, store)

    def unavailable(*_args):
        raise sqlite3.OperationalError("Controlled storage denial")

    monkeypatch.setattr(store, "set_setting", unavailable)
    with pytest.raises(sqlite3.OperationalError):
        controller.select_model("replacement-model", busy=False)
    assert config.model == "original-model"


def test_busy_model_change_never_writes_any_setting(store):
    config = Config(model="original-model")
    controller = SettingsController(config, store)
    with pytest.raises(RuntimeError, match="Finish or stop"):
        controller.select_model("replacement-model", busy=True)
    assert config.model == "original-model"
    assert store.setting("model") is None


def test_client_replacement_happens_before_closing_the_old_client(store):
    controller = SettingsController(Config(), store)
    calls = []
    replacement = SimpleNamespace(url="http://127.0.0.1:11436")
    current = SimpleNamespace(client=SimpleNamespace(close=lambda: calls.append("close old")))
    mobile = SimpleNamespace(replace_api=lambda api: calls.append(("replace", api)))
    controller.replace_client(mobile, current, replacement)
    assert calls == [("replace", replacement), "close old"]


def test_failed_bridge_replacement_never_closes_the_old_client(store):
    controller = SettingsController(Config(), store)
    calls = []

    def denied(_api):
        raise RuntimeError("Controlled active task")

    mobile = SimpleNamespace(replace_api=denied)
    current = SimpleNamespace(client=SimpleNamespace(close=lambda: calls.append("close old")))
    with pytest.raises(RuntimeError):
        controller.replace_client(mobile, current, SimpleNamespace())
    assert calls == []


def test_config_and_ui_read_order_before_partial_setting_write_failure(store, monkeypatch):
    config = Config(ollama_url="http://127.0.0.1:11434", coder="old-coder", context=4096)
    controller = SettingsController(config, store)
    calls = []
    original = store.set_setting

    def coder():
        assert config.ollama_url == "http://127.0.0.1:11436"
        calls.append("read coder")
        return " new-coder "

    def context():
        assert config.coder == "new-coder"
        calls.append("read context")
        return 8192

    def setting(key, value):
        calls.append(key)
        if key == "coder":
            raise sqlite3.OperationalError("Controlled second write failure")
        original(key, value)

    monkeypatch.setattr(store, "set_setting", setting)
    with pytest.raises(sqlite3.OperationalError):
        controller.save_runtime_settings("http://127.0.0.1:11436", coder, context)
    assert calls == ["read coder", "read context", "ollama_url", "coder"]
    assert config.context == 8192
    assert store.setting("ollama_url") == "http://127.0.0.1:11436"
    assert store.setting("coder") is None and store.setting("context") is None


def test_coder_read_failure_preserves_original_config_change_order(store):
    config = Config(coder="old-coder", context=4096)
    controller = SettingsController(config, store)

    def unavailable():
        raise ValueError("Controlled value read failure")

    with pytest.raises(ValueError):
        controller.save_runtime_settings("http://127.0.0.1:11436", unavailable, lambda: 8192)
    assert config.ollama_url == "http://127.0.0.1:11436"
    assert config.coder == "old-coder" and config.context == 4096
    assert store.setting("ollama_url") is None


def test_denied_login_change_cannot_save_enabled_state(store):
    controller = SettingsController(Config(), store)

    def denied(_enabled):
        raise PermissionError("Controlled startup denial")

    with pytest.raises(PermissionError):
        controller.save_login_start(True, denied)
    assert store.setting("login_start") is None


def test_optional_runtime_discovery_changes_only_explicit_environment(store, tmp_path):
    source = tmp_path / "optional-tools"
    executable = source / ".venv/Scripts/python.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"")
    (source / "web-tools").mkdir()
    (source / "models").mkdir()
    environment = {}
    controller = SettingsController(Config(), store, environ=environment)
    assert not controller.select_tools_runtime(str(executable.with_name("other.exe")))
    assert environment == {}
    assert controller.select_tools_runtime(str(executable))
    assert environment["NAADAN_TOOL_PYTHON"] == str(executable)
    assert store.setting("tool_home") == environment["NAADAN_TOOL_HOME"] == str(source)
    assert store.setting("model_home") == environment["NAADAN_MODEL_HOME"] == str(source / "models")


def test_unconfirmed_memory_edit_or_delete_issues_no_capability(store, monkeypatch):
    approvals = Approvals()
    controller = MemoryController(store, approvals)

    def forbidden(*_args):
        raise AssertionError("An unapproved path must not issue a capability")

    monkeypatch.setattr(approvals, "issue", forbidden)
    assert not controller.add_approved("  ")
    assert not controller.edit_approved(1, "A proposed edit", False)
    assert not controller.delete_approved(1, False)
    assert controller.rows() == []


def test_approved_memory_mutations_use_exact_existing_capability_payloads(store, monkeypatch):
    approvals = Approvals()
    controller = MemoryController(store, approvals)
    issued = []
    original = approvals.issue

    def observe(action, payload):
        issued.append((action, dict(payload)))
        return original(action, payload)

    monkeypatch.setattr(approvals, "issue", observe)
    assert controller.add_approved(" Original memory ")
    identifier = controller.rows()[0]["id"]
    assert controller.edit_approved(identifier, " Revised memory ", True)
    assert controller.rows()[0]["content"] == "Revised memory"
    assert controller.delete_approved(identifier, True)
    assert controller.rows() == []
    assert issued == [
        ("memory_write", {"content": "Original memory", "id": None}),
        ("memory_write", {"content": "Revised memory", "id": identifier}),
        ("memory_delete", {"id": identifier}),
    ]


@pytest.mark.parametrize(
    "editor,error", [("{", ValueError), ('[{"action":"shell","prompt":"bad"}]', ValidationError)]
)
def test_invalid_recipe_cannot_be_saved_or_auto_authorized(store, editor, error):
    recipes = Recipes(store, lambda _identifier: None)
    controller = RecipeController(store, recipes)
    try:
        with pytest.raises(error):
            controller.save("Invalid", editor, 0, True)
        assert controller.rows() == []
        assert store.rows("SELECT key FROM settings WHERE key LIKE 'recipe_auto_%'") == []
    finally:
        recipes.close()


def test_scheduled_decision_never_inspects_busy_state_without_automatic_authorization(store):
    recipes = Recipes(store, lambda _identifier: None)
    controller = RecipeController(store, recipes)
    calls = []
    decision = controller.due(1, lambda: calls.append("blocked") or True)
    assert decision.action == "notify" and calls == []


def test_recipe_automatic_choice_is_read_only_after_the_recipe_is_saved(store):
    recipes = Recipes(store, lambda _identifier: None)
    controller = RecipeController(store, recipes)
    calls = []

    def editor():
        calls.append("read editor")
        return '[{"action":"chat","prompt":"First"}]'

    def minutes():
        calls.append("read interval")
        return 0

    def automatic():
        assert controller.rows()[0]["name"] == "Local recipe"
        calls.append("read automatic")
        raise ValueError("Controlled automatic choice failure")

    with pytest.raises(ValueError):
        controller.save("", editor, minutes, automatic)
    assert calls == ["read editor", "read interval", "read automatic"]
    assert len(controller.rows()) == 1
    assert store.rows("SELECT key FROM settings WHERE key LIKE 'recipe_auto_%'") == []


def test_auto_recipe_skips_busy_and_preserves_order_when_explicitly_available(store):
    recipes = Recipes(store, lambda _identifier: None)
    controller = RecipeController(store, recipes, clock=lambda: 123)
    steps = [{"action": "chat", "prompt": "First"}, {"action": "portfolio", "prompt": "Second"}]
    identifier = controller.save("Ordered", json.dumps(steps), 0, True)
    assert controller.due(identifier, lambda: True).action == "skipped"
    ready = controller.due(identifier, lambda: False)
    assert ready.action == "run" and ready.steps == steps
    queue = controller.parse_steps(json.dumps(ready.steps))
    assert controller.next_step(queue) == steps[0]
    assert controller.mode_for(controller.next_step(queue)) == "Build portfolio"
    assert controller.next_step(queue) is None
    assert controller.project_name() == "recipe-portfolio-123"
    assert queue == deque()
