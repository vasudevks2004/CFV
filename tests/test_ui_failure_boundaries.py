"""Unexpected worker failures expose metadata and safe feedback, never payloads."""

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest

from local_foundry.config import Config
from local_foundry.ui.adapters import backups, phone_lifecycle, readiness, runtime_status, updates, workspace

PRIVATE_PAYLOAD = "A private conversation and pairing credential must stay out of diagnostics"


class UnanticipatedFailure(Exception):
    pass


def fail_unexpectedly(*_args: object, **_kwargs: object) -> NoReturn:
    raise UnanticipatedFailure(PRIVATE_PAYLOAD)


class RecordedSignal:
    def __init__(self) -> None:
        self.events: list[tuple[object, ...]] = []

    def emit(self, *arguments: object) -> None:
        self.events.append(arguments)


class InlineThread:
    def __init__(self, *, target: Callable[[], None], daemon: bool) -> None:
        self.target = target

    def start(self) -> None:
        self.target()


def recorded_signals() -> SimpleNamespace:
    return SimpleNamespace(
        **{
            name: RecordedSignal()
            for name in (
                "maintenance",
                "models_checked",
                "telemetry",
                "health_checked",
                "readiness_checked",
                "phone_rebound",
                "activation_checked",
                "restart_prepared",
            )
        }
    )


def assert_private_metadata(caplog, event: str) -> None:
    assert event in caplog.text
    assert "error_type=UnanticipatedFailure" in caplog.text
    assert PRIVATE_PAYLOAD not in caplog.text


def test_model_inventory_worker_redacts_exception_and_surfaces_safe_result(monkeypatch, caplog) -> None:
    monkeypatch.setattr(runtime_status, "Thread", InlineThread)
    window = SimpleNamespace(
        closing=False, signals=recorded_signals(), api=SimpleNamespace(get=fail_unexpectedly)
    )
    runtime_status.refresh_models(window)
    assert_private_metadata(caplog, "ui.models.refresh")
    api, names, status = window.signals.models_checked.events[0]
    assert api is window.api and names == []
    assert status == "Ollama unavailable. Open Settings and choose Retry local AI."
    assert window.signals.maintenance.events == [(status,)]


def test_model_inventory_does_not_publish_to_a_window_closed_during_failure(monkeypatch, caplog) -> None:
    monkeypatch.setattr(runtime_status, "Thread", InlineThread)
    window = SimpleNamespace(closing=False, signals=recorded_signals())

    def closing_failure(*_args: object) -> NoReturn:
        window.closing = True
        fail_unexpectedly()

    window.api = SimpleNamespace(get=closing_failure)
    runtime_status.refresh_models(window)
    assert_private_metadata(caplog, "ui.models.refresh")
    assert not window.signals.models_checked.events
    assert not window.signals.maintenance.events


def test_telemetry_worker_uses_unavailable_marker_instead_of_fake_measurements(monkeypatch, caplog) -> None:
    monkeypatch.setattr(runtime_status, "Thread", InlineThread)
    window = SimpleNamespace(
        closing=False, telemetry_busy=False, signals=recorded_signals(), _sampler=fail_unexpectedly
    )
    runtime_status.poll_telemetry(window)
    assert_private_metadata(caplog, "ui.telemetry.sample")
    assert window.signals.telemetry.events == [({"unavailable": True},)]
    text, tooltip = [], []
    window.resources = SimpleNamespace(setText=text.append, setToolTip=tooltip.append)
    runtime_status.display_telemetry(window, window.signals.telemetry.events[0][0])
    assert not window.telemetry_busy
    assert tooltip == ["Resource readings unavailable. Try again later."]


def test_telemetry_failure_after_close_does_not_publish(monkeypatch, caplog) -> None:
    monkeypatch.setattr(runtime_status, "Thread", InlineThread)
    window = SimpleNamespace(closing=False, telemetry_busy=False, signals=recorded_signals())

    def closing_sample() -> NoReturn:
        window.closing = True
        fail_unexpectedly()

    window._sampler = closing_sample
    runtime_status.poll_telemetry(window)
    assert_private_metadata(caplog, "ui.telemetry.sample")
    assert not window.signals.telemetry.events
    assert not window.signals.maintenance.events


def test_health_worker_redacts_failure_and_preserves_result_identity(monkeypatch, caplog) -> None:
    monkeypatch.setattr(readiness, "Thread", InlineThread)
    health = SimpleNamespace(check=fail_unexpectedly)
    window = SimpleNamespace(closing=False, _health_busy=False, health=health, signals=recorded_signals())
    readiness.check_health(window)
    assert_private_metadata(caplog, "ui.health.check")
    assert window.signals.health_checked.events == [
        (health, False, "Local AI needs attention · check Settings")
    ]


def test_readiness_worker_redacts_failure_and_keeps_all_feature_states_unavailable(
    monkeypatch, caplog, tmp_path: Path
) -> None:
    monkeypatch.setattr(readiness, "Thread", InlineThread)
    monkeypatch.setattr(readiness, "check_readiness", fail_unexpectedly)
    window = SimpleNamespace(
        closing=False,
        _readiness_busy=False,
        api=object(),
        signals=recorded_signals(),
        config=Config(home=tmp_path / "data", project_root=tmp_path / "projects"),
        _maintenance_threads=[],
    )
    readiness.check_feature_readiness(window)
    assert_private_metadata(caplog, "ui.readiness.check")
    identity, report = window.signals.readiness_checked.events[0]
    assert identity == (window.api, window.config.model, window.config.coder)
    assert set(report) == {"chat", "website_generation", "website_tools"}
    assert all(not value["ready"] for value in report.values())
    assert PRIVATE_PAYLOAD not in str(report)


def test_phone_rebind_worker_redacts_failure_and_keeps_actionable_message(monkeypatch, caplog) -> None:
    monkeypatch.setattr(phone_lifecycle, "Thread", InlineThread)
    window = SimpleNamespace(
        closing=False,
        _restore_in_progress=False,
        _phone_rebinding=False,
        _preferred_address=lambda _host: "192.168.1.41",
        phone_dialog=None,
        signals=recorded_signals(),
        mobile=SimpleNamespace(
            info=SimpleNamespace(url="https://192.168.1.40:8765"), rebind=fail_unexpectedly
        ),
    )
    phone_lifecycle.check_phone_network(window)
    assert_private_metadata(caplog, "ui.phone.rebind")
    assert window.signals.phone_rebound.events == [
        ("Phone reconnection needs attention. Open Connect phone to check the current Wi-Fi.",)
    ]


def test_automatic_backup_worker_logs_safe_failure_without_marking_backup_complete(
    monkeypatch, caplog
) -> None:
    monkeypatch.setattr(backups, "Thread", InlineThread)
    writes = []
    store = SimpleNamespace(
        setting=lambda _key: None,
        auto_backup=fail_unexpectedly,
        set_setting=lambda *arguments: writes.append(arguments),
    )
    window = SimpleNamespace(
        closing=False,
        _last_backup_attempt=None,
        _day=lambda: "2026-12-09",
        _monotonic=lambda: 0.0,
        store=store,
        signals=recorded_signals(),
        _maintenance_threads=[],
    )
    backups.automatic_backup(window)
    assert_private_metadata(caplog, "ui.backup.automatic")
    assert not writes
    assert window.signals.maintenance.events == [
        ("Automatic backup needs attention. Open Settings to back up your chats.",)
    ]


def test_update_scan_worker_failure_releases_busy_state_and_surfaces_safe_feedback(
    monkeypatch, caplog
) -> None:
    monkeypatch.setattr(updates, "Thread", InlineThread)
    window = SimpleNamespace(
        closing=False,
        _activation_busy=False,
        _maintenance_threads=[],
        signals=recorded_signals(),
        activation_monitor=SimpleNamespace(scan=fail_unexpectedly),
    )
    updates.check_installed_update(window)
    assert_private_metadata(caplog, "ui.update.scan")
    assert not window._activation_busy
    assert not window.signals.activation_checked.events
    assert window.signals.maintenance.events == [("Installed update check failed. Try again in Settings.",)]


def test_unexpected_restart_preparation_failure_never_publishes_a_launch_command(monkeypatch, caplog) -> None:
    monkeypatch.setattr(updates, "Thread", InlineThread)
    status = SimpleNamespace(installed=object())
    window = SimpleNamespace(
        closing=False,
        _restart_preparing=False,
        _restart_generation=4,
        _maintenance_threads=[],
        signals=recorded_signals(),
        update_message=SimpleNamespace(setText=lambda _text: None),
        activation_monitor=SimpleNamespace(prepare_restart_command=fail_unexpectedly),
    )
    updates._start_restart_preparation(window, status)
    assert_private_metadata(caplog, "ui.update.prepare")
    receipt, message = window.signals.restart_prepared.events[0]
    assert receipt == (None, 4, status.installed)
    assert message == "The update could not be prepared. Try again in Settings."


def test_expected_restart_preparation_error_remains_actionable(monkeypatch, caplog) -> None:
    monkeypatch.setattr(updates, "Thread", InlineThread)

    def invalid_update(*_args: object) -> NoReturn:
        raise ValueError("The signed update is unavailable.")

    window = SimpleNamespace(
        closing=False,
        _restart_preparing=False,
        _restart_generation=2,
        _maintenance_threads=[],
        signals=recorded_signals(),
        update_message=SimpleNamespace(setText=lambda _text: None),
        activation_monitor=SimpleNamespace(prepare_restart_command=invalid_update),
    )
    updates._start_restart_preparation(window, SimpleNamespace(installed=None))
    assert window.signals.restart_prepared.events[0] == ((None, 2, None), "The signed update is unavailable.")
    assert not caplog.records


def test_nonboundary_portfolio_adapter_does_not_swallow_unexpected_failures() -> None:
    window = SimpleNamespace(
        policy=SimpleNamespace(path=fail_unexpectedly), project=SimpleNamespace(text=lambda: "new-portfolio")
    )
    with pytest.raises(UnanticipatedFailure):
        workspace.launch_portfolio(window, "A normal request")
