"""Per-window presentation state; each mutable value belongs to one window."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING

from local_foundry.events import Cancellation

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSystemTrayIcon

    from local_foundry.chat_widgets import ChatMessage
    from local_foundry.diagrams import DiagramPanel
    from local_foundry.ui.workers import JobWorker
    from local_foundry.update_activation import ActivationStatus
    from local_foundry.webcheck import Preview


@dataclass
class WindowState:
    worker: JobWorker | None = None
    active_message: ChatMessage | None = None
    partial: str = ""
    live_response_id: int | None = None
    _job_serial: int = 0
    _checkpoint_at: float = 0.0
    _draft_loading: bool = False
    _health_busy: bool = False
    _health_ready: bool = False
    _model_names: list[str] = field(default_factory=list)
    _restore_in_progress: bool = False
    _unsaved_response: tuple[int, str, str | None] | None = None
    _last_backup_attempt: float | None = None
    _draft_save_failed: bool = False
    _discard_unsaved: bool = False
    _phone_rebinding: bool = False
    _certificate_notice_key: str = ""
    _maintenance_threads: list[Thread] = field(default_factory=list)
    _retry_prompt: str = ""
    _retry_mode: str = "Chat"
    _active_work: bool = False
    _work_message_id: int | None = None
    _work_result_path: Path | None = None
    background_enabled: bool = False
    force_quit: bool = False
    tray: QSystemTrayIcon | None = None
    pending_tokens: str = ""
    conversation_id: int | None = None
    visual_panel: DiagramPanel | None = None
    visual_attempts: int = 0
    visual_history: list[dict] = field(default_factory=list)
    visual_spec: dict | None = None
    recipe_steps: deque = field(default_factory=deque)
    recipe_mode: bool = False
    closing: bool = False
    _sites_preview: Preview | None = None
    _sites_pending_drafts: dict[str, str] = field(default_factory=dict)
    _sites_record: dict | None = None
    _sites_event_keys: set[str] = field(default_factory=set)
    _sites_event_job: str = ""
    _sites_image_key: tuple | None = None
    _readiness_busy: bool = False
    _readiness_cancel: Cancellation = field(default_factory=Cancellation)
    _feature_readiness: dict = field(default_factory=dict)
    _activation_busy: bool = False
    _activation_status: ActivationStatus | None = None
    _restart_requested: bool = False
    _restart_preparing: bool = False
    _restart_generation: int = 0
    _restart_command: list[str] | None = None
