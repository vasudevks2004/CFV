"""Responses widget interactions; domain decisions live in controllers."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap

from local_foundry.chat_metrics import positive_number, record_speed
from local_foundry.chat_widgets import ToolCard
from local_foundry.events import State

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

RESPONSE_CHECKPOINT_SECONDS = 0.25


def job_failed(window: MainWindow, error: str) -> None:
    window.plugins_page.show_error(error)
    window.flush_tokens()
    window.errors.appendPlainText(error)
    window.logs.appendPlainText(error)
    window.retry_button.setVisible(bool(window._retry_prompt))
    if window._active_work:
        window.work_card.finish("stopped" if "Stopped" in error else "failed")
        window.save_work_progress("stopped" if "Stopped" in error else "failed")
    if window.active_message:
        window.active_message.update_text(window.partial + f"\n\n**{error}**")
        window.active_message.finish()
    if window.live_response_id is not None:
        window.persist_response(window.partial, "stopped" if "Stopped" in error else "failed")
        window.live_response_id = None
    elif window.conversation_id and window.partial:
        window.store.message(
            window.conversation_id, "assistant", window.partial, "stopped" if "Stopped" in error else "failed"
        )
    window.recipe_steps.clear()
    window.recipe_mode = False
    window._draft_loading = False
    if window._restore_in_progress:
        window._restore_in_progress = False
        window.assistants.reload()
        window.restart_recipes()
        QTimer.singleShot(100, window.restore_phone_access)


def job_finished(window: MainWindow) -> None:
    window.flush_tokens()
    if window.live_response_id is not None:
        window.persist_response(window.partial, "stopped")
        window.live_response_id = None
    window.stop.setEnabled(False)
    window.stop.hide()
    window.send_button.setEnabled(True)
    window.model.setEnabled(True)
    window.plugins_page.set_busy(False)
    window.refresh_sites()
    window.active_message = None
    window.partial = ""
    window.refresh_history()
    window.refresh_answer_style()
    window._active_work = False
    if window.recipe_steps:
        QTimer.singleShot(100, window.next_recipe_step)


def on_event(window: MainWindow, event: dict) -> None:
    kind, text = event["kind"], event["text"]
    if kind == "state":
        window.task_state = State(event["state"])
        window.task_status.setText(
            {
                State.IDLE: "Ready",
                State.WORKING: "Working…",
                State.WAITING: "Needs attention",
                State.FINISHED: "Done",
                State.FAILED: "Failed",
                State.STOPPED: "Stopped",
            }[window.task_state]
        )
        window.task_status.setToolTip(text)
    elif kind == "token":
        window.pending_tokens += text
        if text and not window.stream_timer.isActive():
            window.stream_timer.start()
        return
    elif kind == "metrics" and hasattr(window, "home_cards"):
        try:
            metrics = json.loads(text)
        except json.JSONDecodeError:
            metrics = None
        if isinstance(metrics, dict) and (speed := positive_number(metrics.get("tokens_per_second"))):
            current = getattr(getattr(window, "config", None), "model", None)
            measured = metrics.get("model") or current
            if measured == current:
                window.home_cards.update_speed({"tokens_per_second": speed})
            if isinstance(measured, str):
                record_speed(getattr(window, "store", None), measured, speed)
    elif kind == "file":
        window.files.addItem(text)
        if window._active_work:
            window.remember_work_result(text)
        target = Path(text).parent / "preview.png"
        if target.exists():
            window.preview_image.setPixmap(
                QPixmap(str(target)).scaledToWidth(800, Qt.TransformationMode.SmoothTransformation)
            )
    elif kind == "diff":
        window.diff.setPlainText(text)
    elif kind == "tests":
        window.tests_output.setPlainText(text)
    elif kind == "spec":
        window.spec_output.setPlainText(text)
    elif kind == "work_plan":
        _show_work_plan(window, text)
    elif kind == "preview":
        window.preview_url.setText(text)
    elif kind == "image":
        window.display_image(json.loads(text))
    elif kind in {"tool", "tool_result"}:
        window.conversation_stack.setCurrentWidget(window.chat_scroll)
        window.messages_layout.addWidget(ToolCard(kind.replace("_", " "), text))
    window.logs.appendPlainText(f"[{event['state']}] {kind}: {text[:4000]}")


def _show_work_plan(window: MainWindow, text: str) -> None:
    steps = json.loads(text)
    window.work_plan.setPlainText("\n".join(f"{step['state'].upper()}  {step['title']}" for step in steps))
    window.work_card.set_steps(steps)
    window.save_work_progress("working")
    window.work_card.show()
    window.workspace_tabs.setCurrentWidget(window.work_plan)


def flush_tokens(window: MainWindow) -> None:
    window.stream_timer.stop()
    window.assistants.flush_display()
    if window.pending_tokens:
        chunk = window.pending_tokens
        window.partial += chunk
        window.pending_tokens = ""
        if (
            window.live_response_id is not None
            and time.monotonic() - window._checkpoint_at >= RESPONSE_CHECKPOINT_SECONDS
        ):
            window.persist_response(window.partial)
            window._checkpoint_at = time.monotonic()
        if window.active_message:
            window.active_message.append_stream(chunk)


def persist_response(window: MainWindow, text: str, status: str | None = None) -> bool:
    if window.live_response_id is None:
        return True
    message_id = window.live_response_id
    try:
        if status is None:
            window.store.checkpoint_response(message_id, text)
        else:
            window.store.finish_response(message_id, text, status)
        window._unsaved_response = None
        return True
    except (sqlite3.Error, OSError):
        window._unsaved_response = (message_id, text, status)
        window.recovery_quit_button.show()
        window.task_status.setText("Not saved")
        window.statusBar().showMessage(
            "Saving failed. Your response is still visible. Keep the window open and free disk space.",
            15000,
        )
        return False


def retry_unsaved_response(window: MainWindow) -> bool:
    if window._unsaved_response is None:
        return True
    identifier, text, status = window._unsaved_response
    try:
        if status is None:
            window.store.checkpoint_response(identifier, text)
        else:
            window.store.finish_response(identifier, text, status)
        window._unsaved_response = None
        window.statusBar().showMessage("Your recovered response has been saved.", 10000)
        return True
    except (sqlite3.Error, OSError):
        return False


def show_result(window: MainWindow, result: object) -> None:
    if isinstance(result, dict) and result.get("passed") is False:
        window.recipe_steps.clear()
        window.recipe_mode = False
    window.flush_tokens()
    text = result if isinstance(result, str) else json.dumps(result, indent=2)
    window.study_followups.setVisible(window.mode.currentText() == "Chat" and bool(text.strip()))
    if window.active_message:
        window.active_message.update_text(text)
        window.active_message.finish()
    elif text:
        window.add_message("assistant", text).finish()
    if window.live_response_id is not None:
        response_id = window.live_response_id
        saved = window.persist_response(text, "finished")
        if window._active_work and saved:
            window.save_work_progress("finished")
            if window._work_result_path is not None:
                try:
                    window.store.set_setting(f"work_result_message:{window.conversation_id}", response_id)
                except (sqlite3.Error, OSError):
                    window.statusBar().showMessage(
                        "Your result file is saved, but its history shortcut could not be saved.", 8000
                    )
        window.live_response_id = None
    elif window.conversation_id:
        window.store.message(window.conversation_id, "assistant", text)
    if isinstance(result, dict) and result.get("folder"):
        screenshot = Path(result["folder"]) / "preview.png"
        if screenshot.exists():
            window.preview_image.setPixmap(
                QPixmap(str(screenshot)).scaledToWidth(800, Qt.TransformationMode.SmoothTransformation)
            )


ACTIONS = (
    job_failed,
    job_finished,
    on_event,
    flush_tokens,
    persist_response,
    retry_unsaved_response,
    show_result,
)
