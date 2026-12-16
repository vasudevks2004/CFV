"""Trusted clicks through the redesigned desktop usability entry points."""
import json

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop

pytest_plugins = ("tests.test_sites_window",)


def _js(qtbot, shell, code):
    output = []
    shell.view.page().runJavaScript(code, 1, output.append)
    qtbot.waitUntil(lambda: bool(output), timeout=4000)
    return output[0]


def _wait_board(qtbot, shell, name):
    qtbot.waitUntil(
        lambda: (shell.wanted or "").startswith(f"{name}-")
        and shell.view.loaded_key == shell.wanted,
        timeout=12000,
    )
    qtbot.waitUntil(
        lambda: bool(_js(qtbot, shell, 'document.documentElement.hasAttribute("data-naadan-present")')),
        timeout=12000,
    )


def _click(qtbot, shell, selector):
    rect = _js(qtbot, shell, """
    (() => {
       const n = document.querySelector(""" + json.dumps(selector) + """);
       if (!n || n.disabled || !n.getClientRects().length) return '';
       const r = n.getBoundingClientRect();
       return JSON.stringify([r.x+r.width/2,r.y+r.height/2]);
    })()
    """)
    assert rect, selector
    x, y = json.loads(rect)
    view = shell.view
    zoom = view.zoomFactor()
    QTest.mouseClick(
        view.focusProxy() or view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        QPoint(round(x * zoom), round(y * zoom)),
    )


def test_home_truthful_controls_and_keyboard(qtbot, desktop):
    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    assert _js(qtbot, shell, 'document.querySelector(".top .pill").innerText') == "Local AI not ready"
    assert not _js(qtbot, shell, '!!document.querySelector("[aria-label=\\"Attach file\\"]")')
    assert "Summarize pasted text" in _js(qtbot, shell, 'document.querySelector("[data-naadan-chips]").innerText')
    window.show_models([window.config.model, "second-model"], "Local test")
    qtbot.waitUntil(
        lambda: _js(qtbot, shell, 'document.querySelector(".top .pill").innerText') == "Offline · Running locally",
        timeout=4000,
    )
    _click(qtbot, shell, '[aria-label="Collapse sidebar"]')
    assert _js(qtbot, shell, 'document.querySelector("[data-naadan-unfold]").textContent.trim()') != "Menu"
    QTest.keyClick(shell.view.focusProxy() or shell.view, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(
        lambda: _js(qtbot, shell, 'document.activeElement.getAttribute("aria-label")') == "Search chats",
        timeout=4000,
    )
    _click(qtbot, shell, '[data-naadan-model-settings]')
    qtbot.waitUntil(lambda: window.pages.currentIndex() == 6, timeout=4000)


def test_exact_site_and_chat_controls_are_real(qtbot, desktop, monkeypatch):
    window = desktop()
    conversation = window.store.conversation("Usability regression")
    window.store.message(conversation, "user", "A test request")
    answer = window.store.message(conversation, "assistant", "A stored test answer")
    window.refresh_history()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'nav [data-naadan-action="sites"]')
    _wait_board(qtbot, shell, "sites")
    _click(qtbot, shell, '[data-naadan-action="workspace-new-site"]')
    qtbot.waitUntil(lambda: _js(qtbot, shell, 'Boolean(document.querySelector("[data-naadan-site-prompt]"))'))
    assert shell.stack.currentWidget() is shell.view
    window.nav.setCurrentRow(0)
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'aside [data-naadan-action="history"]')
    _wait_board(qtbot, shell, "chat")
    _click(qtbot, shell, f'[data-naadan-action="chat-copy"][data-naadan-value="{answer}"]')
    qtbot.waitUntil(lambda: QApplication.clipboard().text() == "A stored test answer", timeout=4000)
    assert _js(qtbot, shell, '!!document.querySelector("[data-naadan-action=chat-read]")')
    dialog_calls = []
    monkeypatch.setattr(window, "edit_answer_preferences", lambda: dialog_calls.append(True))
    _click(qtbot, shell, '[data-naadan-action="chat-answer-style"]')
    qtbot.waitUntil(lambda: bool(dialog_calls), timeout=4000)


def _nav_items(qtbot, shell):
    return json.loads(_js(qtbot, shell, '''JSON.stringify([...document.querySelectorAll(
        'nav[aria-label=Workspace] .it'
    )].filter(n=>n.getClientRects().length).map(n=>[
        n.dataset.naadanAction,n.querySelector('span')?.textContent.trim()
    ]))'''))


def test_sidebar_stays_in_order_and_uses_saved_assistant_name(qtbot, desktop):
    from local_foundry.assistant_name import rename

    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    assert _nav_items(qtbot, shell) == [["work", "Work"], ["sites", "Sites"], ["dot", "Dot"]]
    rename(window.store, "Jarvis")
    window.assistants.page.set_name("Jarvis")
    expected = [["work", "Work"], ["sites", "Sites"], ["dot", "Jarvis"]]
    qtbot.waitUntil(lambda: _nav_items(qtbot, shell) == expected)
    for board in ("dot", "sites", "work", "dot"):
        _click(qtbot, shell, f'nav [data-naadan-action="{board}"]')
        _wait_board(qtbot, shell, board)
        assert _nav_items(qtbot, shell) == expected
    _click(qtbot, shell, '[data-naadan-action="new-chat"]')
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, '[aria-label="Collapse sidebar"]')
    theme = "dark" if window.property("themeMode") == "light" else "light"
    _click(qtbot, shell, f'[aria-label="{theme.capitalize()} mode"]')
    qtbot.waitUntil(lambda: shell.view.loaded_key == f"home-{theme}", timeout=8000)
    _wait_board(qtbot, shell, "home")
    assert _js(qtbot, shell, '!!document.querySelector("[data-naadan-unfold]")')
    _click(qtbot, shell, '[data-naadan-unfold]')
    qtbot.waitUntil(lambda: _nav_items(qtbot, shell) == expected)


def test_chat_code_switch_uses_same_composer_and_routes_backend(qtbot, desktop, monkeypatch):
    window = desktop()
    ident = window.store.conversation("Existing conversation")
    window.store.message(ident, "user", "Previous message")
    window.refresh_history()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'main [data-naadan-action="mode-code"]')
    qtbot.waitUntil(lambda: window.mode.currentText() == "Code")
    assert _js(qtbot, shell, 'document.querySelector("[data-naadan-action=mode-code]").innerText.trim()') == 'Code'
    _click(qtbot, shell, 'main [data-naadan-action="mode-chat"]')
    qtbot.waitUntil(lambda: window.mode.currentIndex() == 0)
    _click(qtbot, shell, 'aside [data-naadan-action="history"]')
    _wait_board(qtbot, shell, "chat")

    _click(qtbot, shell, 'input[aria-label="Message"]')
    QTest.keyClicks(shell.view.focusProxy() or shell.view, "Keep this unsent draft")
    _click(qtbot, shell, 'main [data-naadan-action="mode-code"]')
    qtbot.waitUntil(lambda: window.mode.currentText() == "Code")
    assert window.conversation_id == ident
    assert window.composer.toPlainText() == "Keep this unsent draft"
    assert _js(qtbot, shell, 'document.querySelector("input[aria-label=Message]").value') == "Keep this unsent draft"
    _click(qtbot, shell, 'main [data-naadan-action="mode-chat"]')
    qtbot.waitUntil(lambda: window.mode.currentIndex() == 0)
    _click(qtbot, shell, 'nav [data-naadan-action="work"]')
    _wait_board(qtbot, shell, "work")
    assert window.mode.currentIndex() == 0
    _click(qtbot, shell, '[data-naadan-action="workspace-back-to-chat"]')
    _wait_board(qtbot, shell, "chat")
    assert window.conversation_id == ident
    assert _js(qtbot, shell, 'document.querySelector("input[aria-label=Message]").value') == "Keep this unsent draft"

    dispatched = []
    monkeypatch.setattr("local_foundry.ui.adapters.chat_submit._dispatch",
                        lambda w, p, m, messages: dispatched.append((p, m)))
    _click(qtbot, shell, 'main [data-naadan-action="mode-code"]')
    qtbot.waitUntil(lambda: window.mode.currentText() == "Code")
    _click(qtbot, shell, 'main button[aria-label="Send"]')
    qtbot.waitUntil(lambda: bool(dispatched))
    assert dispatched == [("Keep this unsent draft", "Code")]
