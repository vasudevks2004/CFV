"""Regression coverage for live transcript responsiveness."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from local_foundry.storage import Store
from local_foundry.ui import exact_chat_state
from local_foundry.ui.exact_markdown import markdown_blocks


def test_snapshot_reuses_finished_markdown_and_never_parses_partial(tmp_path, monkeypatch):
    store = Store(tmp_path / "local.db")
    current = store.conversation("Current")
    for index in range(40):
        store.message(current, "assistant", f"**Reply {index}**")
    live = store.message(current, "assistant", "", "working")
    window = SimpleNamespace(
        conversation_id=current,
        conversation_title=SimpleNamespace(toolTip=lambda: "Chat"),
        store=store,
        live_response_id=live,
        partial="### Incomplete\n",
        pending_tokens="",
    )
    calls = []

    def parse(text):
        calls.append(text)
        return markdown_blocks(text)

    monkeypatch.setattr(exact_chat_state, "markdown_blocks", parse)
    for suffix in ("one", "two", "three"):
        window.pending_tokens = suffix
        reply = exact_chat_state.chat_snapshot(window)["messages"][-1]
        assert reply["content"].endswith(suffix)
        assert "markdown" not in reply
    assert len(calls) == 40
    assert not any("Incomplete" in text for text in calls)
    store.finish_response(live, "**Finished**", "finished")
    window.live_response_id = None
    assert exact_chat_state.chat_snapshot(window)["messages"][-1]["markdown"]
    assert calls[-1] == "**Finished**" and len(calls) == 41


def test_stream_coalesces_keeps_draft_scroll_and_formats_on_finish():
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWidgets import QApplication

    web = pytest.importorskip("PySide6.QtWebEngineCore")
    app = QApplication.instance() or QApplication([])
    assert app
    page = web.QWebEnginePage()
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    loaded = []
    page.loadFinished.connect(lambda ok: (loaded.append(ok), loop.quit()))
    board = Path(__file__).resolve().parents[1] / "local_foundry/assets/exact_design/chat-dark.html"
    timer.start(7000)
    page.load(QUrl.fromLocalFile(str(board)))
    loop.exec()
    assert loaded == [True]
    result = []
    history = [
        {"id": str(i), "role": "user", "status": "finished", "content": "Question\n" * 6} for i in range(12)
    ]
    live = {"id": "12", "role": "assistant", "status": "working", "content": "### Starting"}
    state = {"conversation": "1", "messages": history + [live], "busy": True}
    timer.start(5000)
    page.runJavaScript(
        f"""let jobs = [];
        globalThis.requestAnimationFrame = callback => jobs.push(callback);
        {exact_chat_state.CHAT_RENDER_SCRIPT}
        let state = {json.dumps(state)};
        naadanPaintChat(state);
        let tx = document.querySelector('[data-naadan-transcript]');
        tx.style.cssText += 'height:160px;max-height:160px;flex:none';
        tx.scrollTop = 22;
        const before = tx.scrollTop;
        const field = document.querySelector('[aria-label="Message"]');
        field.value = 'my typing';
        const msg = tx.querySelector('[data-naadan-message-id="12"]');
        const node = msg.querySelector('div[style*="pre-wrap"]').firstChild;
        const next = content => ({{...state,
          messages:[...state.messages.slice(0,-1),{{...state.messages.at(-1),content}}]}});
        naadanPaintChat(next('### Starting mid'));
        naadanPaintChat(next('### Starting final partial'));
        const queued = jobs.length;
        jobs.shift()();
        const partial = node.data;
        const stable = node.isConnected;
        const unchanged = before === tx.scrollTop && before > 0 && field.value === 'my typing';
        const latest = document.querySelector('[aria-label="Jump to latest message"]').style.display;
        state.messages.at(-1).status = 'finished';
        state.messages.at(-1).content = '**Complete**';
        state.messages.at(-1).markdown = {json.dumps(markdown_blocks("**Complete**"))};
        naadanPaintChat(state);
        jobs.shift()();
        JSON.stringify({{queued, partial, stable, unchanged, latest,
          final:msg.querySelector('strong')?.textContent, removed:!node.isConnected}});
        """,
        lambda value: (result.append(value), loop.quit()),
    )
    loop.exec()
    assert json.loads(result[0]) == {
        "queued": 1,
        "partial": "### Starting final partial",
        "stable": True,
        "unchanged": True,
        "latest": "inline-flex",
        "final": "Complete",
        "removed": True,
    }
