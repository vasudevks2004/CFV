"""Cross-platform contracts at the native service boundary. No display or model required."""

import os
import sys
from pathlib import Path

import psutil
import pytest

from local_foundry import platform_services, process_windows
from local_foundry.credential_vault import CredentialVault
from local_foundry.events import Cancellation
from local_foundry.processes import run_process
from local_foundry.security import FolderPolicy, PolicyError
from local_foundry.windows_ui import WindowsUI


def test_off_windows_credentials_cannot_be_saved_or_exposed(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_services, "is_windows", lambda: False)
    monkeypatch.setitem(sys.modules, "win32crypt", None)
    vault = CredentialVault(tmp_path)
    existing = tmp_path / "github.dpapi"
    existing.write_bytes(b"prior protected record")
    assert not vault.available("github")
    with pytest.raises(ValueError, match="Windows account protection"):
        vault.save("github", {"token": "in-memory fixture"})
    with pytest.raises(ValueError, match="Windows account protection"):
        vault.load("github")
    with pytest.raises(ValueError, match="Windows account protection"):
        platform_services.protect_account_data(b"data", "fixture")
    with pytest.raises(ValueError, match="Windows account protection"):
        platform_services.unprotect_account_data(existing.read_bytes())
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b"prior protected record"


def test_ui_inspection_checks_the_project_before_invoking_a_native_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_services, "is_windows", lambda: False)
    monkeypatch.setitem(sys.modules, "pywinauto", None)
    with pytest.raises(PolicyError, match="allowlisted project executables"):
        WindowsUI(FolderPolicy([tmp_path])).tree(os.getpid())
    # Resolve the actual executable rather than a venv symlink.
    executable = Path(psutil.Process(os.getpid()).exe()).resolve()
    with pytest.raises(PolicyError, match="only on Windows"):
        WindowsUI(FolderPolicy([executable.parent])).tree(os.getpid())


def test_windows_native_supervision_failure_never_runs_a_child_another_way(tmp_path, monkeypatch):
    def unavailable(*args):
        raise OSError("Windows Job Object unavailable")

    monkeypatch.setattr(platform_services, "is_windows", lambda: True)
    monkeypatch.setattr(process_windows, "run", unavailable)
    with pytest.raises(OSError, match="Job Object unavailable"):
        run_process([sys.executable, "-c", "print(123)"], tmp_path, Cancellation())


def test_host_child_runner_returns_output_and_enforces_deadline(tmp_path):
    output = run_process([sys.executable, "-c", "print('hello')"], tmp_path, Cancellation())
    assert output["returncode"] == 0 and output["output"].strip() == "hello"
    with pytest.raises(TimeoutError):
        run_process([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, Cancellation(), 0.1)
