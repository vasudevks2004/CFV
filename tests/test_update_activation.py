"""Restart preparation is verification only; fixture executables are never run."""

import hashlib
import json
import os
import stat
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from local_foundry import release_update
from local_foundry.update_activation import RestartIntent, UpdateActivationMonitor


@pytest.fixture
def releases(tmp_path):
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    root = tmp_path / "installed"

    def install(version="1.4.0", suffix=b""):
        contents = {
            "naadan.ai.exe": b"Never execute this test fixture" + suffix,
            "_internal/resource.txt": b"Signed application resource",
        }
        manifest = {
            "format": 1,
            "app": "naadan.ai",
            "version": version,
            "platform": "windows-x86_64",
            "entry": "naadan.ai.exe",
            "files": [
                {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                for name, data in contents.items()
            ],
        }
        raw = json.dumps(manifest, sort_keys=True).encode()
        package = tmp_path / (version + "-" + hashlib.sha256(raw).hexdigest()[:16] + ".zip")
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("manifest.json", raw)
            archive.writestr("manifest.sig", private.sign(raw))
            for name, data in contents.items():
                archive.writestr("payload/" + name, data)
        return release_update.install_release(package, root, public_key=public)

    return root, public, install


def monitor(releases, running, **kwargs):
    root, public, _ = releases
    return UpdateActivationMonitor(root, running_executable=running, frozen=True, public_key=public, **kwargs)


def test_identifies_actual_running_release_separately_from_installed_pointer(releases):
    _, _, install = releases
    running = install()
    installed = install("1.4.1")
    watcher = monitor(releases, running)
    status = watcher.scan()
    assert watcher.running_identity() == status.running
    assert status.running.version == "1.4.0"
    assert status.running.executable == running
    assert status.running.build_id == running.parent.name.rsplit("-", 1)[1]
    assert status.installed.version == "1.4.1"
    assert status.installed.executable == installed
    assert status.restart_available
    assert status.state == "restart_required"
    assert status.message == "Update installed — restart to finish"
    assert status.running.build_id in status.running.label


def test_same_semantic_version_with_different_signed_build_still_requires_restart(releases):
    _, _, install = releases
    first = install()
    second = install(suffix=b"A different build of the same version")
    status = monitor(releases, first).scan()
    assert status.restart_available
    assert status.running.version == status.installed.version == "1.4.0"
    assert status.running.build_id != status.installed.build_id
    assert status.installed.executable == second


def test_current_release_has_no_restart_prompt(releases):
    _, _, install = releases
    executable = install("1.4.1")
    status = monitor(releases, executable).scan()
    assert status.state == "current"
    assert not status.restart_available
    assert status.running == status.installed


def test_cached_full_verification_is_reused_but_restart_always_verifies_again(releases, monkeypatch):
    _, _, install = releases
    first = install()
    install("1.4.1")
    watcher = monitor(releases, first)
    original = release_update._verify_installed
    calls = []

    def verify(folder, key):
        calls.append(folder)
        return original(folder, key)

    monkeypatch.setattr(release_update, "_verify_installed", verify)
    status = watcher.scan()
    assert watcher.scan() == status
    assert len(calls) == 1
    command = watcher.prepare_restart_command(status, 12345)
    assert command == [str(status.installed.executable), "--wait-for-exit", "12345"]
    assert len(calls) == 2


def test_source_run_is_labeled_and_does_not_switch_to_an_installed_app(releases, tmp_path):
    root, public, install = releases
    install("1.4.1")
    watcher = UpdateActivationMonitor(
        root,
        running_executable=tmp_path / "python.exe",
        frozen=False,
        source_version="1.4.2",
        public_key=public,
    )
    status = watcher.scan()
    assert status.running.label == "1.4.2 · source run"
    assert status.running.source
    assert status.installed.version == "1.4.1"
    assert status.state == "source"
    assert not status.restart_available


def test_missing_installation_does_not_create_files(releases, tmp_path):
    root, _, _ = releases
    status = monitor(releases, tmp_path / "unrecognized.exe").scan()
    assert status.state == "not_installed"
    assert not root.exists()
    assert not status.restart_available


def test_unrecognized_frozen_process_cannot_prepare_an_installed_restart(releases, tmp_path):
    _, _, install = releases
    install()
    status = monitor(releases, tmp_path / "naadan.ai.exe").scan()
    assert status.running.version == "Unknown running version"
    assert status.state == "unavailable"
    assert not status.restart_available


@pytest.mark.parametrize("target", ["naadan.ai.exe", "_internal/resource.txt", ".release-signature"])
def test_tampering_invalidates_cached_update_and_prevents_restart(releases, target):
    _, _, install = releases
    running = install()
    installed = install("1.4.1")
    watcher = monitor(releases, running)
    status = watcher.scan()
    assert status.restart_available
    (installed.parent / target).write_bytes(b"Changed after update was installed")
    changed = watcher.scan()
    assert changed.state == "unavailable"
    assert not changed.restart_available
    with pytest.raises(ValueError, match="verified|verification|signature|size"):
        watcher.prepare_restart_command(status, 12345)


def test_unlisted_dependency_never_invites_a_restart(releases):
    _, _, install = releases
    first = install()
    second = install("1.4.1")
    (second.parent / "unlisted.dll").write_bytes(b"Not part of the signed release")
    status = monitor(releases, first).scan()
    assert not status.restart_available
    assert "file list" in status.message


def test_restart_hashes_payload_again_even_when_saved_size_and_mtime_match(releases):
    _, _, install = releases
    first = install()
    second = install("1.4.1")
    watcher = monitor(releases, first)
    status = watcher.scan()
    resource = second.parent / "_internal/resource.txt"
    previous = resource.stat()
    resource.write_bytes(b"X" * previous.st_size)
    os.utime(resource, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    with pytest.raises(ValueError, match="verification"):
        watcher.prepare_restart_command(status, 12345)


@pytest.mark.parametrize(
    "pointer",
    [
        {"version": "1.4.1", "release": "../outside"},
        {"version": "1.4.1", "release": "C:/outside"},
        {"version": "9.9.9", "release": None},
        {"version": "1.4.1", "release": "1.4.1-0000000000000000"},
    ],
)
def test_untrusted_or_missing_pointer_target_does_not_offer_restart(releases, pointer):
    root, _, install = releases
    first = install()
    (root / "current.json").write_text(json.dumps(pointer), encoding="utf-8")
    status = monitor(releases, first).scan()
    assert status.state == "unavailable"
    assert not status.restart_available


def test_pointer_version_must_match_signed_version(releases):
    root, _, install = releases
    first = install()
    second = install("1.4.1")
    (root / "current.json").write_text(
        json.dumps({"version": "2.0.0", "release": second.parent.name}), encoding="utf-8"
    )
    status = monitor(releases, first).scan()
    assert not status.restart_available
    assert "pointer does not match" in status.message


def test_pointer_with_duplicate_fields_is_rejected(releases):
    root, _, install = releases
    first = install()
    (root / "current.json").write_text('{"version":"1.4.0","release":"a","release":"b"}', encoding="utf-8")
    status = monitor(releases, first).scan()
    assert not status.restart_available
    assert "duplicate" in status.message


def test_wrong_signing_identity_is_not_accepted(releases):
    root, _, install = releases
    first = install()
    install("1.4.1")
    other = (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    )
    watcher = UpdateActivationMonitor(root, running_executable=first, frozen=True, public_key=other)
    status = watcher.scan()
    assert not status.restart_available
    assert "signature" in status.message


def test_stale_restart_does_not_launch_a_newer_pointer_than_the_user_reviewed(releases):
    _, _, install = releases
    first = install()
    install("1.4.1")
    watcher = monitor(releases, first)
    status = watcher.scan()
    install("1.4.2")
    with pytest.raises(ValueError, match="version changed"):
        watcher.prepare_restart_command(status, 12345)


def test_swapped_pointer_during_verification_is_not_reported_as_ready(releases, monkeypatch):
    _, _, install = releases
    first = install()
    install("1.4.1")
    watcher = monitor(releases, first)
    verify = watcher._verified

    def changed(*args, **kwargs):
        result = verify(*args, **kwargs)
        install("1.4.2")
        return result

    monkeypatch.setattr(watcher, "_verified", changed)
    status = watcher.scan()
    assert not status.restart_available
    assert "changed during verification" in status.message


@pytest.mark.parametrize("pid", [0, -1, True, "123", None])
def test_invalid_previous_process_identity_cannot_be_used(releases, pid):
    _, _, install = releases
    first = install()
    install("1.4.1")
    watcher = monitor(releases, first)
    with pytest.raises(ValueError, match="process identity"):
        watcher.prepare_restart_command(watcher.scan(), pid)


def test_restart_is_never_prepared_for_the_current_version(releases):
    _, _, install = releases
    watcher = monitor(releases, install())
    with pytest.raises(ValueError, match="No verified installed update"):
        watcher.prepare_restart_command(watcher.scan(), 12345)


def test_redirected_payload_is_rejected(releases, tmp_path):
    _, _, install = releases
    first = install()
    second = install("1.4.1")
    external = tmp_path / "external.txt"
    external.write_bytes(b"Signed application resource")
    resource = second.parent / "_internal/resource.txt"
    resource.unlink()
    try:
        resource.symlink_to(external)
    except OSError as error:
        pytest.skip(f"This Windows account cannot create symbolic-link test fixtures: {error}")
    status = monitor(releases, first).scan()
    assert not status.restart_available
    assert "link or redirected" in status.message


def test_windows_reparse_point_is_rejected_without_following_it(releases, monkeypatch):
    _, _, install = releases
    first = install()
    second = install("1.4.1")
    redirected = second.parent / "_internal"
    original = Path.lstat

    def lstat(path, *args, **kwargs):
        details = original(path, *args, **kwargs)
        if path == redirected:
            return SimpleNamespace(
                st_mode=details.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
            )
        return details

    monkeypatch.setattr(Path, "lstat", lstat)
    status = monitor(releases, first).scan()
    assert not status.restart_available
    assert "link or redirected" in status.message


@pytest.mark.parametrize(
    "after_task,busy,unsaved,closing,expected",
    [
        (False, True, False, False, "task_in_progress"),
        (True, True, False, False, "waiting_for_task"),
        (True, False, True, False, "waiting_for_save"),
        (True, False, False, True, "closing"),
        (True, False, False, False, "ready"),
    ],
)
def test_restart_waits_for_tasks_and_unsaved_work(after_task, busy, unsaved, closing, expected):
    intent = RestartIntent()
    intent.request(after_task=after_task)
    assert intent.decision(update_available=True, busy=busy, unsaved=unsaved, closing=closing) == expected
    assert intent.requested  # A failed save/task keeps the request pending.


def test_restart_after_task_requires_explicit_choice_and_can_be_canceled():
    intent = RestartIntent()
    assert intent.decision(update_available=True, busy=False, unsaved=False) == "not_requested"
    intent.request(after_task=True)
    assert intent.decision(update_available=True, busy=True, unsaved=False) == "waiting_for_task"
    assert intent.decision(update_available=True, busy=False, unsaved=False) == "ready"
    intent.cancel()
    assert intent.decision(update_available=True, busy=False, unsaved=False) == "not_requested"
    assert not intent.after_task


def test_waiting_restart_does_not_proceed_if_installed_update_becomes_unavailable():
    intent = RestartIntent()
    intent.request(after_task=True)
    assert intent.decision(update_available=False, busy=False, unsaved=False) == "update_unavailable"
