"""Allowlisted native controls for the audited Chat board."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any
from uuid import UUID

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from PySide6.QtWidgets import QApplication

from local_foundry.security import PolicyError
from local_foundry.ui.exact_work_board import quiet_busy
from local_foundry.ui.read_aloud import ReadButton

CHAT_ACTIONS = frozenset(("chat-copy", "chat-read", "chat-answer-style", "chat-stop", "chat-retry", "chat-open-code"))
_MESSAGE_KEY = re.compile(r"[1-9][0-9]{0,18}\Z", re.ASCII)
_SQLITE_MAX_ID = 2**63 - 1
_ACTION_SIZE = 256_000
_TERMINAL = {"finished", "failed", "stopped"}


class ExactChatActions:
    """Route explicit controls without taking speech/clipboard text from the WebView."""

    def __init__(self, window: Any) -> None:
        self.window = window
        self._read_id: str | None = None
        self._read_conversation: int | None = None
        self._speech_text = ""
        self._button = ReadButton(window.reader, lambda: self._speech_text)
        self._button.setParent(window)
        self._button.hide()

    def state(self) -> dict[str, Any]:
        window = self.window
        if self._read_conversation != window.conversation_id:
            self.stop_reading()
        active = window.reader.active is self._button
        if not active:
            self._clear_read()
        return {
            "speaking": self._read_id if active else None,
            "answer_style": window.answer_style_button.text(),
            "busy": quiet_busy(window),
            "can_stop": self._can_stop(),
            "can_retry": self._can_retry(),
        }

    def stop_reading(self) -> None:
        if self.window.reader.active is self._button:
            self.window.reader.stop()
        self._clear_read()

    def _clear_read(self) -> None:
        self._read_id = None
        self._read_conversation = None
        self._speech_text = ""

    def _can_stop(self) -> bool:
        button = self.window.stop
        return quiet_busy(self.window) and not button.isHidden() and button.isEnabled()

    def _can_retry(self) -> bool:
        button = self.window.retry_button
        return not quiet_busy(self.window) and not button.isHidden() and button.isEnabled()

    def _message(self, key: str) -> dict[str, Any] | None:
        current = self.window.conversation_id
        if (
            type(current) is not int or current < 1 or not _MESSAGE_KEY.fullmatch(key)
            or int(key) > _SQLITE_MAX_ID
        ):
            return None
        try:
            rows = self.window.store.rows(
                "SELECT role,status,substr(content,1,?) AS content FROM messages "
                "WHERE conversation_id=? AND id=? AND role IN ('user','assistant')",
                (_ACTION_SIZE, current, int(key)),
            )
        except (OSError, sqlite3.Error):
            return None
        return rows[0] if rows else None

    def dispatch(self, name: str, value: str) -> bool:
        """Consume a recognized action only; the shell also gates the active Chat board."""
        if name not in CHAT_ACTIONS:
            return False
        window = self.window
        if name == "chat-open-code":
            row = self._message(value)
            if row and row["role"] == "assistant" and row["status"] == "finished":
                try:
                    reference = window.store.setting("code_result:" + value)
                    if not isinstance(reference, str):
                        return True
                    root = window.config.project_root.resolve()
                    relative = Path(reference).relative_to(root)
                    if len(relative.parts) != 2 or relative.parts[0] != "code":
                        return True
                    ident = relative.parts[1]
                    if str(UUID(ident)) != ident:
                        return True
                    path = window.policy.path(relative)
                    if path.is_dir() and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                        window.statusBar().showMessage("Couldn't open the local source folder.", 6000)
                except (ValueError, OSError, sqlite3.Error, PolicyError):
                    window.statusBar().showMessage("The local source folder is no longer available.", 6000)
            return True
        if name in ("chat-copy", "chat-read"):
            row = self._message(value)
            if not row or not row["content"] or row["status"] not in _TERMINAL:
                return True
            if name == "chat-copy":
                QApplication.clipboard().setText(row["content"])
                window.statusBar().showMessage("Message copied.", 2500)
            elif row["role"] == "assistant":
                if window.reader.active is self._button and self._read_id == value:
                    self.stop_reading()
                else:
                    self.stop_reading()
                    self._read_id = value
                    self._read_conversation = window.conversation_id
                    self._speech_text = row["content"]
                    window.reader.toggle(self._button)
        elif not value:
            if name == "chat-answer-style" and not window.is_busy():
                window.edit_answer_preferences()
            elif name == "chat-stop" and self._can_stop():
                window.stop_task()
            elif name == "chat-retry" and self._can_retry():
                window.retry_last_message()
        return True
