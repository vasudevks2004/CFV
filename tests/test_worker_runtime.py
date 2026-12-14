"""Optional tools use a captured, supervised console Python in frozen builds."""

import json
import runpy
import sys
import time
from pathlib import Path
from threading import Thread

import psutil
import pytest

from local_foundry.events import Cancellation, Cancelled
from local_foundry.images import generate
from local_foundry.processes import run_process, worker_command
from local_foundry.security import FolderPolicy
from local_foundry.webcheck import browser_check

CONSOLE_PYTHON = str(Path(sys.executable).resolve())
WORKER = """
import json, os, subprocess, sys, time
from pathlib import Path
spec = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
if spec.get('mode') == 'cancel':
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    Path(spec['ready']).write_text(json.dumps({'pid': os.getpid(), 'child': child.pid}), encoding='utf-8')
    while True:
        time.sleep(.05)
print('worker diagnostic', file=sys.stderr, flush=True)
print(json.dumps({'passed': True, 'errors': [], 'viewport': spec.get('viewport')}), flush=True)
"""


def installed_workers(tmp_path, monkeypatch):
    package = tmp_path / "installed" / "tool-runtime" / "local_foundry"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    for name in ("browser_worker.py", "image_worker.py"):
        (package / name).write_text(WORKER, encoding="utf-8")
    application = tmp_path / "installed" / "naadan.ai.exe"
    application.write_bytes(b"not invoked")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(package.parent.parent), raising=False)
    monkeypatch.setattr(sys, "executable", str(application))
    monkeypatch.setenv("NAADAN_TOOL_PYTHON", CONSOLE_PYTHON)
    return package


def test_desktop_build_stages_importable_external_workers(tmp_path):
    builder = Path(__file__).resolve().parents[1] / "scripts/build-desktop.py"
    runtime = runpy.run_path(str(builder))["stage_workers"](tmp_path)
    probe = (
        "from pathlib import Path\n"
        "from local_foundry import browser_worker, diagnostics, image_worker, telemetry\n"
        "for module in (browser_worker, diagnostics, image_worker, telemetry):\n"
        "    assert Path(module.__file__).resolve().is_relative_to(Path.cwd() / 'tool-runtime')\n"
        "print('ready')"
    )
    result = run_process(
        [CONSOLE_PYTHON, "-B", "-P", "-c", probe], tmp_path, Cancellation(), env={"PYTHONPATH": str(runtime)}
    )
    assert result["returncode"] == 0, result["output"]
    assert result["output"].strip() == "ready"


def test_source_worker_command_preserves_existing_interpreter_and_import_behavior(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setenv("NAADAN_TOOL_PYTHON", "ignored-source-setting")
    command, environment = worker_command("local_foundry.browser_worker", "request with spaces.json")
    assert command == [sys.executable, "-B", "-m", "local_foundry.browser_worker", "request with spaces.json"]
    assert environment == {}


@pytest.mark.parametrize("module", ["os", "local_foundry.tools", "local_foundry.browser_worker;extra"])
def test_only_fixed_optional_worker_modules_are_accepted(module):
    with pytest.raises(ValueError, match="Only the browser and image workers"):
        worker_command(module)


@pytest.mark.parametrize("configured", ["", "relative/python.exe", "missing"])
def test_frozen_missing_or_relative_runtime_is_actionable(tmp_path, monkeypatch, configured):
    installed_workers(tmp_path, monkeypatch)
    monkeypatch.setenv(
        "NAADAN_TOOL_PYTHON", str(tmp_path / "missing-python.exe") if configured == "missing" else configured
    )
    with pytest.raises(RuntimeError, match="Advanced settings"):
        worker_command("local_foundry.browser_worker")


def test_frozen_runtime_cannot_recurse_into_the_gui_executable(tmp_path, monkeypatch):
    installed_workers(tmp_path, monkeypatch)
    monkeypatch.setenv("NAADAN_TOOL_PYTHON", sys.executable)
    with pytest.raises(RuntimeError, match="Advanced settings"):
        worker_command("local_foundry.image_worker")


def test_frozen_missing_installed_worker_requires_repair(tmp_path, monkeypatch):
    package = installed_workers(tmp_path, monkeypatch)
    (package / "browser_worker.py").unlink()
    with pytest.raises(RuntimeError, match="repair the desktop installation"):
        worker_command("local_foundry.browser_worker")


def test_frozen_external_browser_result_is_captured_and_project_cannot_shadow_worker(tmp_path, monkeypatch):
    installed_workers(tmp_path, monkeypatch)
    project = tmp_path / "generated"
    poison = project / "local_foundry"
    poison.mkdir(parents=True)
    (poison / "__init__.py").write_text(
        "raise RuntimeError('Generated project was imported')", encoding="utf-8"
    )
    command, environment = worker_command("local_foundry.browser_worker", "request.json")
    assert command[:5] == [CONSOLE_PYTHON, "-B", "-P", "-m", "local_foundry.browser_worker"]
    assert environment["PYTHONPATH"] == str(tmp_path / "installed" / "tool-runtime")
    result = browser_check(project, "http://127.0.0.1:12345", [], Cancellation(), viewport=(390, 844))
    assert result == {"passed": True, "errors": [], "viewport": {"width": 390, "height": 844}}
    assert not (tmp_path / "installed/tool-runtime/local_foundry/__pycache__").exists()


def test_frozen_missing_browser_runtime_returns_failed_prerequisite_report(tmp_path, monkeypatch):
    installed_workers(tmp_path, monkeypatch)
    monkeypatch.delenv("NAADAN_TOOL_PYTHON")
    result = browser_check(tmp_path, "http://127.0.0.1:12345", [], Cancellation())
    assert result["passed"] is False and "Advanced settings" in result["errors"][0]


def test_frozen_image_runtime_is_validated_before_importing_optional_packages(tmp_path, monkeypatch):
    installed_workers(tmp_path, monkeypatch)
    monkeypatch.delenv("NAADAN_TOOL_PYTHON")
    with pytest.raises(RuntimeError, match="Advanced settings"):
        generate(None, FolderPolicy([tmp_path]), "fixture", tmp_path / "result.png", Cancellation())
    assert not (tmp_path / "result.request.json").exists()


def test_external_worker_and_its_descendant_remain_cancellable(tmp_path, monkeypatch):
    installed_workers(tmp_path, monkeypatch)
    spec = tmp_path / "cancel.json"
    ready = tmp_path / "ready.json"
    spec.write_text(json.dumps({"mode": "cancel", "ready": str(ready)}), encoding="utf-8")
    command, environment = worker_command("local_foundry.browser_worker", str(spec))
    cancel = Cancellation()
    outcomes = []

    def run():
        try:
            outcomes.append(run_process(command, tmp_path, cancel, 15, environment))
        except Exception as exc:
            outcomes.append(exc)

    thread = Thread(target=run, daemon=True)
    thread.start()
    owned = []
    try:
        deadline = time.monotonic() + 6
        while not ready.exists() and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists(), outcomes
        record = json.loads(ready.read_text(encoding="utf-8"))
        worker = psutil.Process(record["pid"])
        owned = [worker, *worker.children(recursive=True)]
        assert any(process.pid == record["child"] for process in owned)
    finally:
        cancel.stop()
        thread.join(6)
    assert not thread.is_alive()
    assert len(outcomes) == 1 and isinstance(outcomes[0], Cancelled)
    deadline = time.monotonic() + 5
    while any(process.is_running() for process in owned) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not any(process.is_running() for process in owned)
