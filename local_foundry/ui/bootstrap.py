"""Small startup stages keep composition separate from page behavior."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon

from local_foundry import preview, update_activation
from local_foundry.branding import APP_ICON, WINDOW_NAME
from local_foundry.diagnostics import log_unexpected
from local_foundry.runtime_health import RuntimeHealth
from local_foundry.ui.build_pages import build_pages
from local_foundry.ui.call_dialog import CallDialog
from local_foundry.ui.signal_relay import SignalRelay

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow


def connect_signals(window: MainWindow) -> None:
    window._signal_relay = SignalRelay(window)
    for name in (
        "network",
        "recipe",
        "telemetry",
        "models",
        "mobile",
        "health",
        "health_checked",
        "models_checked",
        "maintenance",
        "phone_rebound",
        "readiness_checked",
        "activation_checked",
        "restart_prepared",
    ):
        getattr(window.signals, name).connect(getattr(window._signal_relay, name))


def initialize_window(window: MainWindow) -> None:
    window.phone_dialog = None
    window.setWindowTitle(f"{WINDOW_NAME} · Local AI workspace")
    window.setWindowIcon(QIcon(str(APP_ICON)))
    window.resize(1360, 900)
    window.setMinimumSize(840, 660)
    build_pages(window)
    window.voice_call = CallDialog(window)
    window.call_button.clicked.connect(window.voice_call.open)
    window.activation_monitor = update_activation.UpdateActivationMonitor()
    if preview.active():
        window.running_version.setText("Local preview · Separate chats, settings and connections")
        window.installed_version.setText("Manage updates and Windows startup in the regular app.")
    else:
        version = window.activation_monitor.running_identity().label
        window.running_version.setText("Running version: " + version)
    window.health = RuntimeHealth(window.config.ollama_url, window.config.home)
    _configure_timers(window)
    _start_views(window)
    window.assistants.start()
    _schedule_initial_checks(window)
    if getattr(sys, "frozen", False) and not preview.active():
        from local_foundry.ui.exact_desktop_shell import enable_exact_desktop

        try:
            enable_exact_desktop(window)
        except (OSError, RuntimeError, ValueError) as error:
            log_unexpected("exact_design.startup", error)


def _timer(window: MainWindow, name: str, interval: int, action: str, single: bool = False) -> QTimer:
    timer = QTimer(window)
    timer.setInterval(interval)
    timer.setSingleShot(single)
    timer.timeout.connect(window.dispatcher.slot(action))
    setattr(window, name, timer)
    return timer


def _configure_timers(window: MainWindow) -> None:
    _timer(window, "activation_timer", 30000, "check_installed_update")
    _timer(window, "draft_timer", 300, "save_current_draft", True)
    # Discard Qt arguments; QTimer.start also has an integer overload.
    window.composer.textChanged.connect(lambda: window.draft_timer.start())  # noqa: PLW0108
    window.mode.currentTextChanged.connect(lambda: window.draft_timer.start())  # noqa: PLW0108
    _timer(window, "health_timer", 15000, "check_health")
    _timer(window, "phone_timer", 10000, "check_phone_network")
    _timer(window, "backup_timer", 3600000, "automatic_backup")
    _timer(window, "phone_certificate_timer", 3600000, "check_phone_certificate")
    if window.background_enabled:
        window.install_tray()
        window.health_timer.start()
        window.phone_timer.start()
        window.phone_certificate_timer.start()
        window.backup_timer.start()


def _start_views(window: MainWindow) -> None:
    window.apply_theme()
    window.refresh_history()
    window.refresh_memory()
    window.refresh_recipes()
    window.recipes.start()
    _timer(window, "stream_timer", 40, "flush_tokens", True)
    _timer(window, "monitor_timer", 3000, "poll_telemetry").start()
    window.telemetry_busy = False


def _schedule_initial_checks(window: MainWindow) -> None:
    for delay, action in (
        (100, "refresh_models"),
        (150, "poll_telemetry"),
        (200, "restore_phone_access"),
        (0, "restore_current_draft"),
        (0, "refresh_sites"),
    ):
        QTimer.singleShot(delay, window.dispatcher.slot(action))
    if window.background_enabled:
        if not preview.active():
            window.activation_timer.start()
            QTimer.singleShot(600, window.dispatcher.slot("check_installed_update"))
        for delay, action in (
            (800, "check_feature_readiness"),
            (500, "check_health"),
            (1500, "automatic_backup"),
            (1200, "check_phone_certificate"),
        ):
            QTimer.singleShot(delay, window.dispatcher.slot(action))
