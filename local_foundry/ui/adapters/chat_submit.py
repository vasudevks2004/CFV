"""Render chat admission and dispatch display-free model operations."""

from __future__ import annotations

import re
import sqlite3
from typing import TYPE_CHECKING

from local_foundry import preview
from local_foundry.agent import Agent
from local_foundry.answer_preferences import prepare_chat
from local_foundry.controllers.operations import run_chat, run_work
from local_foundry.dialogue import desktop_dialogue
from local_foundry.events import Task
from local_foundry.teaching import build_chat_messages, normalize_style
from local_foundry.tools import Registry

if TYPE_CHECKING:
    from local_foundry.ui.main_window import MainWindow

TITLE_CHARACTERS = 55
_SITE_REQUEST = re.compile(
    r"^\s*(?:please\s+)?(?:build|create|make|design|generate)\b[^\n.!?]{0,140}"
    r"\b(?:web\s*sites?|landing\s+pages?|web\s+apps?|web\s+pages?)\b", re.IGNORECASE
)


def send(window: MainWindow) -> None:
    if window.is_busy():
        return
    try:
        with window.mobile.desktop_guard():
            window._send_reserved()
    except (RuntimeError, sqlite3.Error, OSError, ValueError) as error:
        window.statusBar().showMessage(str(error), 5000)


def send_desktop(window: MainWindow) -> None:
    """Handle intentional desktop commands, never recipes, retries or phone requests."""
    from local_foundry.ui.adapters.stark_actions import handle_exact, recognizes

    prompt = window.composer.toPlainText().strip()
    shell = getattr(window, "exact_shell", None)
    if not preview.active() and shell is not None and window.mode.currentText() == "Code" and _SITE_REQUEST.search(prompt):
        if shell.open_code_site(prompt):
            window.composer.clear()
            window.save_current_draft()
        return
    if preview.active() or not recognizes(prompt):
        window.send()
        return
    if window.is_busy():
        return
    try:
        with window.mobile.desktop_guard():
            if window.is_busy():
                return
            _admit(window, prompt, direct=True)
            try:
                text = handle_exact(window, prompt, window.config.home)
            except (OSError, RuntimeError, ValueError):
                text = "I couldn't verify the action. Check its target before trying again."
            window.active_message.update_text(text or "The desktop action was not recognized.")
            window.active_message.finish()
            window.persist_response(text or "The desktop action was not recognized.", "finished")
            window.live_response_id = None
            window.active_message = None
            window.refresh_history()
            window.refresh_answer_style()
    except (RuntimeError, sqlite3.Error, OSError, ValueError) as error:
        window.statusBar().showMessage(str(error), 5000)


def _send_reserved(window: MainWindow) -> None:
    if window.is_busy():
        return
    prompt = window.composer.toPlainText().strip()
    if not prompt:
        return
    mode = _admit(window, prompt)
    serial = window._job_serial
    messages = [] if mode == "Code" else window.conversations.messages(
        window.conversation_id,
        window.use_memory.isChecked(),
        memory_budget=window.config.context // 4 if mode == "Chat" else None,
    )
    _dispatch(window, prompt, mode, messages)
    if window._job_serial == serial and window.live_response_id is not None:
        _failed_to_start(window)


def _admit(window: MainWindow, prompt: str, *, direct: bool = False) -> str:
    previous = window.conversation_id
    conversation, response = window.conversations.admit(previous, prompt)
    window.conversation_id, window.live_response_id = conversation, response
    window.composer.clear()
    if previous is None:
        window.delete_chat_button.show()
    title = window.conversations.title(conversation)
    window.conversation_title.setText(
        title[:TITLE_CHARACTERS] + ("…" if len(title) > TITLE_CHARACTERS else "")
    )
    window.conversation_title.setToolTip(title)
    window.chat_scroll.to_end()
    window.add_message("user", prompt)
    window.active_message = window.add_message("assistant", "")
    window.study_followups.hide()
    window.partial = window.pending_tokens = ""
    mode = window.mode.currentText()
    window._retry_prompt, window._retry_mode = ("" if direct else prompt), mode
    window.retry_button.hide()
    window._active_work = not direct and mode == "Work · Plan & draft"
    if window._active_work:
        _prepare_work(window, response, conversation)
    return str(mode)


def _prepare_work(window: MainWindow, response: int, conversation: int) -> None:
    window.work_card.reset()
    window._work_result_path = None
    window._work_message_id = response
    window.conversations.reset_work_result(conversation)
    window.work_card.show()


def _dispatch(window: MainWindow, prompt: str, mode: str, messages: list[dict]) -> None:
    if mode == "Work · Plan & draft":
        window.start_job(lambda task: run_work(window.api, window.config, prompt, task))
    elif mode == "Code":
        from local_foundry.controllers.code_workspace import run_code

        def finished(result):
            if isinstance(result, dict) and isinstance(result.get("folder"), str):
                response = window.live_response_id
                if response is not None:
                    try:
                        window.store.set_setting(f"code_result:{response}", result["folder"])
                    except (OSError, sqlite3.Error):
                        pass
                window.show_result(str(result.get("text") or "Source files saved locally."))
            else:
                window.show_result(str(result))
        window.start_job(lambda task: run_code(window.api, window.config, prompt, task), callback=finished)
    elif mode == "Build portfolio":
        window.launch_portfolio(prompt)
    elif mode == "Explain visually":
        window.explain(prompt)
    elif mode == "Project tools":
        _start_tools(window, messages)
    else:
        _start_chat(window, prompt, messages)


def _start_tools(window: MainWindow, messages: list[dict]) -> None:
    def operation(task: Task) -> str:
        registry = Registry(window.policy, window.approvals, task.cancel, window.api)
        assert window.worker  # noqa: S101 -- Active worker invariant after job admission.
        return Agent(window.api, registry, window.worker.approve).run(
            window.config.model,
            messages,
            task,
            window.config.context,
        )

    window.start_job(operation)


def _start_chat(window: MainWindow, prompt: str, messages: list[dict]) -> None:
    prepared = prepare_chat(window.store, window.conversation_id, prompt, messages)
    window.refresh_answer_style()
    window._retry_prompt = prepared["effective_prompt"]
    messages = build_chat_messages(
        prepared["messages"],
        normalize_style(window.store.setting("explanation_style", "guided")),
        profile=prepared["profile"],
    )
    dialogue = desktop_dialogue(messages, window.config.context, prepared["profile"])
    window.start_job(lambda task: run_chat(window.api, window.config, prepared, dialogue, task))


def _failed_to_start(window: MainWindow) -> None:
    window.persist_response("This request did not start. Please try again.", "failed")
    window.live_response_id = None
    if window.active_message:
        window.active_message.update_text(
            "This request did not start. Please check the selected tool and try again."
        )
        window.active_message.finish()
    window.active_message = None


ACTIONS = (send, send_desktop, _send_reserved)
