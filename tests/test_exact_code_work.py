"""Visible Chat/Code and independent Work workflows with controlled model jobs."""

from threading import Event
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from local_foundry.ui.exact_desktop_shell import enable_exact_desktop
from tests.test_exact_usability_clicks import _click, _js, _wait_board

pytest_plugins = ("tests.test_sites_window",)


def type_in(qtbot, shell, selector, text):
    _click(qtbot, shell, selector)
    QTest.keyClicks(shell.view.focusProxy() or shell.view, text)


def test_work_running_keeps_its_own_draft_and_leaves_chat_untouched(qtbot, desktop, monkeypatch):
    entered = Event()
    release = Event()

    def work(runner, prompt, cancel, *, identifier, progress, text):
        progress([{"title": "Draft an outline", "state": "working"}])
        text("Revising the draft")
        entered.set()
        if not release.wait(6):
            raise ValueError("Test timed out")
        cancel.check()
        root = runner.policy.path(f"work/{identifier}")
        root.mkdir(parents=True)
        (root / "result.md").write_text("# A finished draft\n\nWork text", encoding="utf-8")
        progress([{"title": "Draft an outline", "state": "finished"}])
        return "Work text"

    monkeypatch.setattr("local_foundry.ui.exact_work_board.WorkRunner.run", work)
    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    type_in(qtbot, shell, '[aria-label="Prompt"]', "Leave this in Chat")
    _click(qtbot, shell, 'nav [data-naadan-action="work"]')
    _wait_board(qtbot, shell, "work")
    try:
        type_in(qtbot, shell, '[data-naadan-work-prompt]', "Write a client update")
        _click(qtbot, shell, '[data-naadan-action="workspace-work-submit"]')
        qtbot.waitUntil(entered.is_set)
        qtbot.waitUntil(lambda: _js(qtbot, shell, 'document.querySelector("[data-naadan-work-prompt]").value') == "")
        type_in(qtbot, shell, '[data-naadan-work-prompt]', "My next Work draft")
        qtbot.waitUntil(lambda: shell.work_board.prompt == "My next Work draft")
        assert window.conversation_id is None
        assert window.composer.toPlainText() == "Leave this in Chat"
        assert window.store.rows("SELECT id FROM conversations") == []
        release.set()
        qtbot.waitUntil(lambda: shell.work_board.active is None, timeout=5000)
        qtbot.waitUntil(lambda: _js(qtbot, shell, 'document.querySelector("[aria-label=\\\"Work draft\\\"]").innerText'
                                    '.includes("A finished draft")'))
        assert _js(qtbot, shell, 'document.querySelector("[data-naadan-work-prompt]").value') == "My next Work draft"
        assert shell.work_board.state()["tasks"][0]["label"] == "Write a client update"
        _click(qtbot, shell, '[data-naadan-action="workspace-back-to-chat"]')
        _wait_board(qtbot, shell, "home")
        assert _js(qtbot, shell, 'document.querySelector("[aria-label=Prompt]").value') == "Leave this in Chat"
    finally:
        release.set()


def test_code_website_opens_designed_sites_composer(qtbot, desktop):
    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'main [data-naadan-action="mode-code"]')
    qtbot.waitUntil(lambda: window.mode.currentText() == "Code")
    type_in(qtbot, shell, '[aria-label="Prompt"]', 'Build a portfolio website')
    _click(qtbot, shell, 'main [aria-label="Send"]')
    _wait_board(qtbot, shell, "sites")
    qtbot.waitUntil(lambda: _js(qtbot, shell, 'document.querySelector("[data-naadan-site-prompt]")?.value || ""')
                   == "Build a portfolio website")
    assert shell.stack.currentWidget() is shell.view
    assert window.sites_page.site_id == ""


def test_code_app_emits_local_source_link(qtbot, desktop, monkeypatch):
    from local_foundry.events import State

    calls = []

    def build(_api, config, prompt, task):
        calls.append(prompt)
        task.transition(State.WORKING)
        directory = config.project_root / "code" / str(uuid4())
        directory.mkdir(parents=True)
        (directory / "main.py").write_text("print('hello')\n")
        return {"folder": str(directory), "text": "Created **local sources**. Nothing ran."}

    monkeypatch.setattr("local_foundry.controllers.code_workspace.run_code", build)
    window = desktop()
    shell = enable_exact_desktop(window)
    _wait_board(qtbot, shell, "home")
    _click(qtbot, shell, 'main [data-naadan-action="mode-code"]')
    qtbot.waitUntil(lambda: window.mode.currentText() == "Code")
    type_in(qtbot, shell, '[aria-label="Prompt"]', "Create a Python habit tracker")
    _click(qtbot, shell, 'main [aria-label="Send"]')
    _wait_board(qtbot, shell, "chat")
    qtbot.waitUntil(lambda: _js(qtbot, shell, '''Boolean(document.querySelector(
        '[data-naadan-action=chat-open-code]')?.getClientRects().length)'''), timeout=5000)
    assert calls == ["Create a Python habit tracker"]
    assert window.conversation_id is not None
