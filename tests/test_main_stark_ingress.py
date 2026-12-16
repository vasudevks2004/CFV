"""Visible desktop entry points for the scoped STARK actions in main Naadan."""

from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from local_foundry.ui.adapters import stark_actions
from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from tests.test_exact_usability_clicks import _click, _js, _wait_board

pytest_plugins = ("tests.test_sites_window",)


class ApprovalClicker(QObject):
    """Catch a real explicit native confirmation, but never launch a real app."""

    def __init__(self, selection):
        super().__init__()
        self.selection = selection
        self.seen = []
        self.startTimer(30)

    def timerEvent(self, _event):
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox) and modal.windowTitle() == "STARK action approval":
            self.seen.append(modal.text())
            button = modal.button(self.selection)
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def enter(qtbot, shell, selector, text):
    _click(qtbot, shell, selector)
    QTest.keyClicks(shell.view.focusProxy() or shell.view, text)
    QTest.keyClick(shell.view.focusProxy() or shell.view, Qt.Key.Key_Return)


def test_approved_actions_in_existing_chat_new_chat_and_dot(desktop, qtbot, monkeypatch):
    calls = []
    monkeypatch.setattr(stark_actions, "interactive_stark", lambda: True)
    monkeypatch.setattr(stark_actions, "launch_verified", calls.append)
    window = desktop()
    ident = window.store.conversation("Read-only QA history")
    window.store.message(ident, "user", "Previous message")
    window.refresh_history()
    shell = enable_exact_desktop(window)
    clicker = ApprovalClicker(QMessageBox.StandardButton.Cancel)

    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'aside [data-naadan-action="history"]')
    _wait_board(qtbot, shell, "chat")
    enter(qtbot, shell, 'input[aria-label="Message"]', "open notpad")
    qtbot.waitUntil(lambda: "Cancelled" in window.store.messages(ident)[-1]["content"], timeout=7000)
    qtbot.waitUntil(lambda: _js(qtbot, shell, 'document.querySelector("input[aria-label=Message]").value') == "")
    assert not calls

    clicker.selection = QMessageBox.StandardButton.Open
    enter(qtbot, shell, 'input[aria-label="Message"]', "open notepad")
    qtbot.waitUntil(lambda: calls == ["notepad"], timeout=7000)
    assert window.conversation_id == ident
    assert "verified" in window.store.messages(ident)[-1]["content"]
    _click(qtbot, shell, '[data-naadan-action="new-chat"]')
    _wait_board(qtbot, shell, "home")
    enter(qtbot, shell, '[aria-label="Prompt"]', "open calculator")
    _wait_board(qtbot, shell, "chat")
    qtbot.waitUntil(lambda: calls == ["notepad", "calculator"], timeout=7000)

    _click(qtbot, shell, 'nav [data-naadan-action="dot"]')
    _wait_board(qtbot, shell, "dot")
    enter(qtbot, shell, 'input[aria-label="Command"]', "open notepad")
    qtbot.waitUntil(lambda: calls == ["notepad", "calculator", "notepad"], timeout=7000)
    assert "verified" in window.assistants.context.messages()[-1].text
    assert len(clicker.seen) == 4


def test_programmatic_dom_click_never_reaches_the_approval(desktop, qtbot, monkeypatch):
    seen = []
    monkeypatch.setattr(stark_actions, "handle_exact", lambda *_args: seen.append(True))
    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    assert _js(qtbot, shell, '''(() => {
        document.querySelector('[aria-label="Prompt"]').value = 'open notepad';
        document.querySelector('button[aria-label="Send"]').click();
        return true;
    })()''')
    qtbot.wait(100)
    assert not seen
    assert window.conversation_id is None


def test_standard_send_does_not_check_desktop_commands(desktop, monkeypatch):
    from local_foundry.ui.adapters import chat_submit

    window = desktop()
    ordinary = []
    monkeypatch.setattr(stark_actions, "recognizes", lambda *_args: (_ for _ in ()).throw(
        AssertionError("Programmatic requests must not enter the automation router.")
    ))
    monkeypatch.setattr(chat_submit, "_dispatch", lambda w, p, m, messages: ordinary.append(p))
    window.composer.setPlainText("open notepad")
    # This is the path used by the recipe and retry actions.
    window.send()
    assert ordinary == ["open notepad"]
