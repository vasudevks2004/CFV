"""Accessible desktop chrome for Naadan's local workspace."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import QSize, Qt, QSignalBlocker
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QHBoxLayout, QListWidgetItem, QMenuBar, QMessageBox, QToolButton, QWidget

from local_foundry.theme import icon
from local_foundry.ui.exact_nav_history import ExactNavHistory
from local_foundry.ui.exact_work_board import quiet_busy

_FLUSH = r"""(() => {
 const val = sel => document.querySelector(sel)?.value || '';
 const work = document.querySelector('[data-naadan-work-identity]');
 const site = document.querySelector('[data-naadan-sites-identity]');
 return JSON.stringify({
   chat: val('[data-naadan-prompt],textarea[aria-label="Prompt"],input[aria-label="Prompt"],input[aria-label="Message"]'),
   work: work ? {identity: work.dataset.naadanWorkIdentity, prompt: val('[data-naadan-work-prompt]')} : null,
   site: site ? {identity: site.dataset.naadanSitesIdentity, name: val('[data-naadan-site-name]'),
     prompt: val('[data-naadan-site-prompt]')} : null
 });
})()"""


class DesktopMenu:
    def __init__(self, shell):
        self.shell = shell
        self.window = shell.window
        self.history = ExactNavHistory()
        self._theme = ""
        self._restoring = False
        self._captured_focus = None
        self._pending = False
        self.bar = QMenuBar(self.window)
        self.bar.setObjectName("naadanDesktopMenu")
        self.bar.setNativeMenuBar(False)

        controls = QWidget(self.bar)
        row = QHBoxLayout(controls)
        row.setContentsMargins(4, 0, 8, 0)
        row.setSpacing(2)
        self.sidebar = self._toolbar_button(row, "Toggle sidebar", "", self.toggle_sidebar)
        self.back = self._toolbar_button(row, "Go back", "‹", lambda: self.navigate(-1))
        self.forward = self._toolbar_button(row, "Go forward", "›", lambda: self.navigate(1))
        self.bar.setCornerWidget(controls, Qt.Corner.TopLeftCorner)

        file = self.bar.addMenu("&File")
        self._add(file, "&New chat", lambda: self.save_then(self.window.new_chat))
        self._add(file, "&Save draft", lambda: self.save_then(self._saved), "Ctrl+S")
        self._add(file, "&Settings", lambda: self.save_then(self.window.toggle_settings))
        file.addSeparator()
        self._add(file, "&Quit Naadan", lambda: self.save_then(self.window.quit_application), "Ctrl+Q")

        edit = self.bar.addMenu("&Edit")
        edit.aboutToShow.connect(self._capture_focus)
        for label, web, method in (
            ("&Undo", "Undo", "undo"), ("&Redo", "Redo", "redo"),
            ("Cu&t", "Cut", "cut"), ("&Copy", "Copy", "copy"),
            ("&Paste", "Paste", "paste"), ("Select &all", "SelectAll", "selectAll"),
        ):
            self._add(edit, label, lambda _checked=False, a=web, m=method: self.edit(a, m))
        edit.addSeparator()
        self._add(edit, "Search &chats", self.window.focus_search)

        view = self.bar.addMenu("&View")
        self._add(view, "Toggle &sidebar", self.toggle_sidebar)
        self.back_action = self._add(view, "Go &back", lambda: self.navigate(-1), "Alt+Left")
        self.forward_action = self._add(view, "Go &forward", lambda: self.navigate(1), "Alt+Right")
        view.addSeparator()
        self._add(view, "&Light theme", lambda: self.save_then(lambda: self.window.change_theme("light")))
        self._add(view, "&Dark theme", lambda: self.save_then(lambda: self.window.change_theme("dark")))

        help_menu = self.bar.addMenu("&Help")
        self._add(help_menu, "&Keyboard shortcuts", self.shortcuts, "F1")
        self._add(help_menu, "&About Naadan", self.about)
        self.window.setMenuBar(self.bar)
        self.refresh()

    def _toolbar_button(self, layout, name, glyph, callback):
        button = QToolButton()
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.setText(glyph)
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(30, 29)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _add(self, menu, label, callback, shortcut=None):
        action = QAction(label, menu)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(callback)
        menu.addAction(action)
        return action

    def _capture_focus(self):
        self._captured_focus = self.window.focusWidget()

    def edit(self, web, native):
        if self.shell.stack.currentWidget() is self.shell.view:
            self.shell.view.page().triggerAction(getattr(QWebEnginePage.WebAction, web))
        else:
            target = self._captured_focus or self.window.focusWidget()
            method = getattr(target, native, None)
            if callable(method):
                method()

    def _saved(self):
        self.window.statusBar().showMessage("Draft saved on this device.", 2500)

    def save_then(self, callback):
        """Flush the currently visible editor before switching routes or closing."""
        shell = self.shell
        if self._pending or self.window.closing:
            return

        def persist():
            board = self.window.pages.currentIndex()
            if board == 1:
                return shell.work_board.save_draft()
            if board == 7:
                return self.window.save_sites_drafts()
            if board == 8 and self.window.assistants.ready:
                return self.window.assistants.flush()
            if board == 0:
                return self.window.save_current_draft()
            return True

        if not shell._is_active() or shell.stack.currentWidget() is not shell.view:
            if persist():
                callback()
            return
        origin = self.route()
        self._pending = True

        def done(raw):
            self._pending = False
            if self.window.closing or self.route() != origin:
                return
            import json
            try:
                if not isinstance(raw, str) or len(raw) > 80000:
                    return
                values = json.loads(raw)
                if origin and origin[0] == 0:
                    body = values.get("chat", "")
                    if isinstance(body, str) and len(body) <= 16000:
                        shell.bridge.action("draft", body)
                elif values.get("work") is not None:
                    shell.bridge.action("workspace-work-draft", json.dumps(values["work"], ensure_ascii=False))
                elif values.get("site") is not None:
                    shell.bridge.action("workspace-sites-draft", json.dumps(values["site"], ensure_ascii=False))
                if persist():
                    callback()
            except (ValueError, OSError, sqlite3.Error, RuntimeError):
                self.window.statusBar().showMessage("Your draft could not be saved. Keep Naadan open.", 8000)

        shell.view.page().runJavaScript(_FLUSH, 1, done)

    def toggle_sidebar(self):
        shell = self.shell
        if shell._is_active() and shell.stack.currentWidget() is shell.view:
            mode = "open" if shell.bridge._sidebar_collapsed else "closed"
            shell.bridge.action("sidebar", mode)
        elif hasattr(self.window, "home_shell"):
            side = self.window.home_shell[1]
            if side._rail.isVisible():
                side.expand_sidebar()
            else:
                side.collapse_sidebar()

    def route(self):
        w = self.window
        index = w.pages.currentIndex()
        if index == 0:
            return (0, w.conversation_id, w.mode.currentText())
        if index == 7:
            return (7, w.sites_page.site_id if self.shell.sites_editor.open else None, "")
        if index in {1, 6, 8}:
            return (index, None, "")
        return None

    def refresh(self):
        if self.window.closing or self.shell._route_hold:
            return
        theme = "light" if self.window.property("themeMode") == "light" else "dark"
        if self._theme != theme:
            self._theme = theme
            bg, ink, muted, hover, edge = (
                ("#f4f6f2", "#20241e", "#485246", "#e4e9df", "#dce2d7")
                if theme == "light" else
                ("#191b18", "#e8ebe5", "#b7beb1", "#30362c", "#2b3029")
            )
            self.sidebar.setIcon(icon("panel-left", muted))
            self.bar.setStyleSheet(f"""
                QMenuBar#naadanDesktopMenu {{background:{bg};color:{ink};border-bottom:1px solid {edge};}}
                QMenuBar#naadanDesktopMenu::item {{padding:6px 11px;margin:2px 1px;border-radius:5px;background:transparent;}}
                QMenuBar#naadanDesktopMenu::item:selected {{background:{hover};color:{ink};}}
                QMenuBar#naadanDesktopMenu QToolButton {{background:transparent;border:0;border-radius:5px;color:{muted};font-size:20px;}}
                QMenuBar#naadanDesktopMenu QToolButton:hover {{background:{hover};color:{ink};}}
                QMenuBar#naadanDesktopMenu QToolButton:focus {{border:1px solid {muted};}}
                QMenuBar#naadanDesktopMenu QToolButton:disabled {{color:{edge};background:transparent;}}
                QMenuBar#naadanDesktopMenu QMenu {{background:{bg};color:{ink};border:1px solid {edge};padding:5px;}}
                QMenuBar#naadanDesktopMenu QMenu::item {{padding:6px 28px 6px 14px;border-radius:5px;}}
                QMenuBar#naadanDesktopMenu QMenu::item:selected {{background:{hover};color:{ink};}}
            """)
        current = self.route()
        if current is not None and not self._restoring:
            self.history.record(current)
        allowed = not quiet_busy(self.window)
        for control in (self.back, self.back_action):
            control.setEnabled(allowed and self.history.can_back)
        for control in (self.forward, self.forward_action):
            control.setEnabled(allowed and self.history.can_forward)

    def navigate(self, delta):
        self.refresh()
        target = self.history.peek(delta)
        if target is None or quiet_busy(self.window):
            return
        self.save_then(lambda: self._restore(delta, target))

    def _restore(self, delta, target):
        if self.history.peek(delta) != target or quiet_busy(self.window):
            return
        index, key, mode = target
        w = self.window
        shell = self.shell
        self._restoring = True
        try:
            with shell.hold_route():
                if index == 0:
                    if key is None:
                        w.new_chat()
                    else:
                        rows = w.store.rows("SELECT title FROM conversations WHERE id=?", (key,))
                        if not rows:
                            self.history.commit(delta)
                            w.statusBar().showMessage("That saved conversation is no longer available.", 5000)
                            return
                        item = QListWidgetItem(str(rows[0]["title"])[:160])
                        item.setData(Qt.ItemDataRole.UserRole, key)
                        w.open_conversation(item, lazy_native=True)
                    if w.mode.findText(mode) >= 0:
                        w.mode.setCurrentText(mode)
                elif index == 1:
                    with QSignalBlocker(w.nav):
                        w.show_workspace()
                    w.sidebar_stack.setCurrentIndex(0)
                elif index == 7:
                    ok = shell.sites_editor.gallery() if key is None else shell.sites_editor.action(
                        "workspace-site" if key else "workspace-new-site", key or "")
                    if not ok:
                        return
                    w.nav.setCurrentRow(7)
                else:
                    w.nav.setCurrentRow(index)
            if self.route() == target:
                self.history.commit(delta)
        except (LookupError, OSError, ValueError, RuntimeError, sqlite3.Error):
            w.statusBar().showMessage("Could not return to that view. Your drafts are unchanged.", 5000)
        finally:
            self._restoring = False
            self.refresh()

    def shortcuts(self):
        QMessageBox.information(self.window, "Naadan keyboard shortcuts",
                                "Ctrl+N   New chat\nCtrl+K   Search chats\nCtrl+S   Save draft\n"
                                "Alt+Left / Alt+Right   Back / Forward\nCtrl+Q   Quit Naadan")

    def about(self):
        status = self.window.running_version.text().strip()
        QMessageBox.about(self.window, "About Naadan",
                          "Naadan.ai\nLocal AI workspace for Chat, Code, Work, Sites, and Dot.\n\n" + status)
