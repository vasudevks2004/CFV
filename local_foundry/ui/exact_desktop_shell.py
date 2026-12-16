"""Keep the native app authoritative while rendering the original local design."""

from __future__ import annotations

from contextlib import contextmanager

from PySide6.QtCore import QObject, QSignalBlocker, QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QStackedWidget

from local_foundry import preview
from local_foundry.diagnostics import log_unexpected
from local_foundry.ui.exact_design_view import ExactDesignView

_ROUTES = {1: "work", 7: "sites", 8: "dot"}
_SETTINGS = 6


class ExactDesktopShell(QObject):
    def __init__(self, window, view):
        from local_foundry.ui.exact_chat_state import CHAT_RENDER_SCRIPT
        from local_foundry.ui.exact_chat_actions import ExactChatActions
        from local_foundry.ui.exact_home_bridge import install_home_bridge
        from local_foundry.ui.exact_sites_editor import ExactSitesEditor
        from local_foundry.ui.exact_work_board import ExactWorkBoard

        super().__init__(window)
        self.window = window
        self.chat_actions = ExactChatActions(window)
        self.sites_editor = ExactSitesEditor(window)
        self.work_board = ExactWorkBoard(window)
        self.view = view
        self.stack = QStackedWidget()
        self.native = window.takeCentralWidget()
        if self.native is None:
            raise RuntimeError("Native desktop content is not ready.")
        self.stack.addWidget(self.native)
        self.stack.addWidget(view)
        window.setCentralWidget(self.stack)
        self.native_override = False
        self.enabled = True
        self.wanted: str | None = None
        self._last_workspace_state = None
        self._painted_key: str | None = None
        self._board_generation = 0
        self._route_hold = 0
        self._failed: set[str] = set()
        self.bridge = install_home_bridge(
            self.view,
            window,
            active=self._is_active,
            on_theme=lambda _theme: self.refresh(),
            on_action=self._action,
            extra_state=self._state,
            extra_script=CHAT_RENDER_SCRIPT,
        )
        self.bridge.painted.connect(self._painted)
        self.view.verified_load.connect(self._loaded)
        self.view.page().renderProcessTerminated.connect(self._renderer_stopped)
        window.pages.currentChanged.connect(self._navigate)
        window.nav.itemClicked.connect(self._resume_from_native_navigation)
        window.conversation_stack.currentChanged.connect(self._navigate)
        window.mode.currentIndexChanged.connect(self.refresh)
        self._poll = QTimer(self)
        self._poll.setInterval(250)
        self._poll.timeout.connect(self._tick)
        from local_foundry.ui.exact_desktop_menu import DesktopMenu

        self.desktop_menu = DesktopMenu(self)
        self._poll.start()
        self._fallback_shortcut = QShortcut("Ctrl+Shift+F12", window)
        self._fallback_shortcut.activated.connect(self._toggle_native)
        QTimer.singleShot(0, self.refresh)

    def _board(self) -> str | None:
        index = self.window.pages.currentIndex()
        if index == 0:
            if self.window.mode.currentIndex() not in (0, 1) and self.window.mode.currentText() != "Code":
                return None
            if self.window.conversation_stack.currentWidget() is self.window.empty_state:
                kind = "home"
            else:
                kind = "chat"
        else:
            kind = _ROUTES.get(index)
        if not kind or index == _SETTINGS:
            return None
        theme = "light" if self.window.property("themeMode") == "light" else "dark"
        return f"{kind}-{theme}"

    def _is_active(self) -> bool:
        return bool(
            self.enabled and not self.native_override
            and self.wanted and self.wanted not in self._failed
            and self.view.current_key == self.wanted
        )

    def _navigate(self, *_args) -> None:
        self.native_override = False
        self.refresh()

    def _resume_from_native_navigation(self, _item) -> None:
        if self.native_override and self._board() is not None:
            self.native_override = False
            self.refresh()

    @contextmanager
    def hold_route(self):
        # Replacing one conversation briefly selects the empty native page.
        # Never start a second WebEngine navigation for that intermediate state.
        self._route_hold += 1
        try:
            yield
        finally:
            self._route_hold -= 1
            if not self._route_hold:
                self.refresh()

    def refresh(self, *_args) -> None:
        if self._route_hold:
            return
        previous = self.wanted
        self.wanted = self._board()
        if previous and previous.startswith("chat-") and not (self.wanted or "").startswith("chat-"):
            self.chat_actions.stop_reading()
        if not self.enabled or self.native_override or not self.wanted or self.wanted in self._failed:
            self._show_native_content()
            return
        if self.view.current_key == self.wanted:
            if self.view.loaded_key == self.wanted:
                self._tick()
                if previous != self.wanted or self.stack.currentWidget() is not self.view:
                    # A cancelled intermediate navigation may already have hidden
                    # this document. Bring a verified same-route document back.
                    self._painted()
            return
        self._last_workspace_state = None
        self._painted_key = None
        self._board_generation += 1
        key, generation = self.wanted, self._board_generation

        def begin(_result=None):
            if generation != self._board_generation or key != self.wanted or self.native_override:
                return
            try:
                self.stack.setCurrentWidget(self.view)
                self.view.show_board(key)
            except (OSError, ValueError) as error:
                self._failed.add(key)
                self._show_native_content()
                log_unexpected("exact_design.load", error)
                return
            QTimer.singleShot(8000, lambda: self._fallback_if_not_painted(key, generation))

        if self.stack.currentWidget() is self.view and self.view.loaded_key:
            # A previous board must not remain visible under the new selection.
            self.view.page().runJavaScript(
                "document.documentElement.removeAttribute('data-naadan-present')", 1, begin
            )
        else:
            begin()

    def _fallback_if_not_painted(self, key: str, generation: int) -> None:
        if self._board_generation == generation and self.wanted == key and self._painted_key != key:
            self._failed.add(key)
            self._show_native_content()

    def _show_native_content(self) -> None:
        from local_foundry.ui.adapters.history import restore_native_history

        self.stack.setCurrentWidget(self.native)
        restore_native_history(self.window)

    def _renderer_stopped(self, *_args) -> None:
        key = self.view.current_key
        if key and key == self.wanted:
            self._failed.add(key)
            self._show_native_content()
            self.window.statusBar().showMessage(
                "The chat view stopped. Open another conversation or restart Naadan to retry.", 10000
            )

    def show_native(self) -> None:
        self.native_override = True
        self._show_native_content()

    def _toggle_native(self) -> None:
        if self.native_override:
            self.native_override = False
            self.refresh()
            if self._is_active() and self.view.loaded_key == self.wanted:
                self._painted()
        else:
            self.show_native()

    def _loaded(self, ok: bool) -> None:
        if not ok and self.view.current_key and self.view.current_key == self.wanted:
            self._failed.add(self.wanted)
            self._show_native_content()
        elif self._is_active():
            self._tick()
            if self._painted_key == self.wanted:
                self._painted()

    def _painted(self) -> None:
        if not self._is_active():
            return
        key = self.view.current_key
        if key is None or self.view.url().fileName() != key + ".html":
            return
        self._painted_key = key
        if self.view.loaded_key != key:
            return

        def reveal(_result=None):
            if self._is_active() and key == self.wanted:
                self.view.page().runJavaScript(
                    "document.documentElement.setAttribute('data-naadan-present', '')", 1,
                )
                self.stack.setCurrentWidget(self.view)

        if not self._paint_workspace(force=True, callback=reveal):
            reveal()

    def _tick(self) -> None:
        if self.wanted != self._board():
            self.refresh()
        self.desktop_menu.refresh()
        if (self.stack.currentWidget() is self.native
                and getattr(self.window, "_exact_native_history_pending", False)
                and self.window.live_response_id is None):
            from local_foundry.ui.adapters.history import restore_native_history

            restore_native_history(self.window)
        if not self._is_active() or self.view.loaded_key != self.wanted:
            return
        self.bridge.sync()
        self._paint_workspace()

    def _paint_workspace(self, *, force=False, callback=None) -> bool:
        from local_foundry.ui.exact_workspace_state import workspace_paint_script, workspace_state

        board = (self.wanted or "").split("-")[0]
        if board not in ("work", "sites", "dot"):
            return False
        if board == "work":
            self.work_board.enter()
            state = self.work_board.state()
        elif board == "sites" and self.sites_editor.open:
            state = self.sites_editor.state()
        else:
            state = workspace_state(self.window, board)
        if state != self._last_workspace_state or force:
            self._last_workspace_state = state
            script = workspace_paint_script(board, state)
            if callback is None:
                self.view.page().runJavaScript(script, 1)
            else:
                self.view.page().runJavaScript(script, 1, callback)
            return True
        return False

    def open_code_site(self, brief: str) -> bool:
        if not 0 < len(brief) <= 8000 or not self.sites_editor.action("workspace-new-site", ""):
            return False
        page = self.window.sites_page
        old = page.prompt.toPlainText()
        adopted = not old.strip() or old.strip() == brief
        if adopted:
            page.prompt.setPlainText(brief)
            adopted = self.window.save_sites_drafts()
        else:
            page.show_error("Your existing site draft is open. The Code request is still in your chat.")
        self.window.nav.setCurrentRow(7)
        return adopted

    def focus_history_search(self) -> bool:
        if not self._is_active() or self.stack.currentWidget() is not self.view:
            return False
        self.view.setFocus()
        self.view.page().runJavaScript("globalThis.naadanFocusHistorySearch?.()", 1)
        return True

    def _state(self, _window=None) -> dict | None:
        from local_foundry.ui.exact_chat_state import chat_snapshot

        if self.wanted and self.wanted.startswith("chat-") and self._is_active():
            return {**chat_snapshot(self.window), **self.chat_actions.state()}
        return None

    def _action(self, name: str, value: str) -> bool:
        from local_foundry.ui.exact_workspace_state import workspace_intent

        board = (self.wanted or "").split("-")[0]
        if board == "chat" and self.chat_actions.dispatch(name, value):
            return True
        if board == "work" and name == "workspace-back-to-chat" and not value:
            from local_foundry.ui.adapters.navigation import navigate

            mode = self.window.mode.currentText()
            with QSignalBlocker(self.window.nav):
                self.window.nav.setCurrentRow(0)
            navigate(self.window, 0, composer=True)
            if mode == "Code":
                self.window.mode.setCurrentText(mode)
            return True
        if board == "work" and (name.startswith("workspace-work-") or name in {
            "workspace-new-task", "workspace-result", "workspace-copy-result", "workspace-export-result"
        }):
            try:
                if self.work_board.action(name, value):
                    self._paint_workspace()
            except (OSError, ValueError, RuntimeError):
                self.window.statusBar().showMessage("Work kept your draft; this action couldn't finish.", 8000)
            return True
        if board == "sites" and (name.startswith("workspace-sites-") or name in {
            "workspace-new-site", "workspace-site"
        }):
            if self.sites_editor.guarded_action(name, value):
                self._paint_workspace()
            return True
        if name.startswith("workspace-") and board == "dot":
            return workspace_intent(self.window, board, name, value, show_native=self.show_native)
        if name == "work":
            with QSignalBlocker(self.window.nav):
                self.window.show_workspace()
            self.window.sidebar_stack.setCurrentIndex(0)
            return True
        if name == "sites":
            if self.sites_editor.gallery():
                self.window.nav.setCurrentRow(7)
                if board == "sites":
                    self._paint_workspace()
            return True
        if name == "dot":
            self.window.nav.setCurrentRow(8)
            return True
        if name == "manage-models":
            self.window.open_settings()
            return True
        return False


def enable_exact_desktop(window) -> ExactDesktopShell | None:
    if preview.active():
        return None
    if getattr(window, "exact_shell", None) is not None:
        return window.exact_shell
    view = ExactDesignView()
    shell = ExactDesktopShell(window, view)
    window.exact_shell = shell
    return shell
